"""Streaming chat model clients: OpenAI-compatible HTTP and a zero-key mock."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

import httpx

from app.config import Settings
from app.services.chunker import estimate_tokens

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """Chat model failure; the message is safe to show in the UI."""


@dataclass(slots=True)
class ToolCallDelta:
    index: int
    id: str | None = None
    name: str | None = None
    arguments: str | None = None


@dataclass(slots=True)
class LLMEvent:
    content: str = ""
    tool_calls: list[ToolCallDelta] = field(default_factory=list)
    finish_reason: str | None = None
    usage: dict[str, int] | None = None


class LLMClient:
    def stream_chat(
        self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]
    ) -> AsyncIterator[LLMEvent]:  # pragma: no cover - protocol
        raise NotImplementedError


def _safe_detail(body: str) -> str:
    detail = body
    try:
        payload = json.loads(body)
        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, dict):
                detail = str(error.get("message") or error.get("code") or body)
            elif error:
                detail = str(error)
            else:
                detail = str(payload.get("message") or payload.get("detail") or body)
    except Exception:
        pass
    detail = re.sub(r"\s+", " ", detail).strip()
    return detail[:300]


async def _iter_sse_data(lines: AsyncIterator[str]) -> AsyncIterator[str]:
    """Yield SSE ``data`` payloads from OpenAI-compatible stream lines."""
    data_lines: list[str] = []
    async for raw_line in lines:
        line = raw_line.rstrip("\r")
        if not line:
            if data_lines:
                yield "\n".join(data_lines)
                data_lines.clear()
            continue
        if line.startswith(":"):
            continue
        if line.startswith("data:"):
            value = line[5:]
            if value.startswith(" "):
                value = value[1:]
            data_lines.append(value)
    if data_lines:
        yield "\n".join(data_lines)


class OpenAICompatibleLLM(LLMClient):
    """Calls ``POST {llm_base_url}/chat/completions`` with ``stream: true``."""

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.llm_base_url.rstrip("/")
        self.api_key = settings.llm_api_key.strip()
        self.model = settings.llm_model
        self.timeout = settings.llm_timeout_seconds
        self.temperature = settings.llm_temperature
        self.max_tokens = settings.llm_max_tokens

    async def stream_chat(
        self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]
    ) -> AsyncIterator[LLMEvent]:
        if not self.api_key:
            raise LLMError("尚未配置 LLM_API_KEY，无法调用对话模型")

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": list(messages),
            "stream": True,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if tools:
            payload["tools"] = list(tools)
            payload["tool_choice"] = "auto"

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "text/event-stream",
        }
        timeout = httpx.Timeout(self.timeout, connect=15.0)
        try:
            async with (
                httpx.AsyncClient(timeout=timeout) as client,
                client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                ) as response,
            ):
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", errors="replace")
                    raise LLMError(
                        f"对话模型请求失败（HTTP {response.status_code}）：{_safe_detail(body)}"
                    )
                async for data_line in _iter_sse_data(response.aiter_lines()):
                    if data_line.strip() == "[DONE]":
                        break
                    try:
                        data = json.loads(data_line)
                    except json.JSONDecodeError:
                        logger.warning("Ignoring malformed SSE payload from LLM provider")
                        continue
                    if not isinstance(data, dict):
                        continue
                    if data.get("error"):
                        raise LLMError(f"对话模型返回错误：{_safe_detail(data_line)}")

                    usage = data.get("usage")
                    if isinstance(usage, dict):
                        yield LLMEvent(
                            usage={
                                "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                                "completion_tokens": int(usage.get("completion_tokens") or 0),
                                "total_tokens": int(usage.get("total_tokens") or 0),
                            }
                        )

                    for choice in data.get("choices") or []:
                        if not isinstance(choice, dict):
                            continue
                        delta = choice.get("delta") or {}
                        content = delta.get("content")
                        deltas: list[ToolCallDelta] = []
                        for tool_call in delta.get("tool_calls") or []:
                            if not isinstance(tool_call, dict):
                                continue
                            function = tool_call.get("function") or {}
                            deltas.append(
                                ToolCallDelta(
                                    index=int(tool_call.get("index") or 0),
                                    id=tool_call.get("id"),
                                    name=function.get("name"),
                                    arguments=function.get("arguments"),
                                )
                            )
                        finish_reason = choice.get("finish_reason")
                        if content or deltas or finish_reason:
                            yield LLMEvent(
                                content=content if isinstance(content, str) else "",
                                tool_calls=deltas,
                                finish_reason=finish_reason,
                            )
        except LLMError:
            raise
        except httpx.TimeoutException as exc:
            raise LLMError("对话模型响应超时，请稍后重试或减少生成长度") from exc
        except httpx.TransportError as exc:
            raise LLMError("无法连接对话模型，请检查 LLM_BASE_URL 与网络") from exc


_SMALL_TALK_RE = re.compile(
    r"^(?:你好|您好|嗨|哈喽|hi|hello|hey|谢谢|感谢|多谢|你是谁|你能做什么|你可以做什么|"
    r"怎么用|使用说明)[\s!！。,.，?？~～]*$",
    flags=re.I,
)


def _keywords(text: str) -> set[str]:
    lowered = text.lower()
    words = set(re.findall(r"[a-z0-9_]{2,}", lowered))
    for run in re.findall(r"[\u3400-\u9fff]+", lowered):
        words.update(run[index : index + 2] for index in range(max(0, len(run) - 1)))
    return words


def _best_excerpt(content: str, query: str, max_chars: int = 180) -> str:
    clean = re.sub(r"\s+", " ", content).strip()
    if len(clean) <= max_chars:
        return clean
    sentences = [
        sentence.strip()
        for sentence in re.split(r"(?<=[。！？!?])|(?<=\. )", clean)
        if sentence.strip()
    ]
    if not sentences:
        return clean[:max_chars].rstrip() + "…"
    query_terms = _keywords(query)
    scored: list[tuple[int, int, str]] = []
    for index, sentence in enumerate(sentences):
        score = len(query_terms & _keywords(sentence))
        scored.append((score, -index, sentence))
    scored.sort(reverse=True)

    selected: set[int] = set()
    total = 0
    for score, negative_index, sentence in scored:
        if score == 0 and selected:
            break
        index = -negative_index
        current_len = len(" ".join(sentences[i] for i in sorted(selected)))
        if current_len + len(sentence) + 1 > max_chars and selected:
            continue
        selected.add(index)
        total += len(sentence) + 1
        if total >= max_chars * 0.75:
            break
    excerpt = " ".join(sentences[index] for index in sorted(selected))
    if not excerpt:
        excerpt = sentences[0]
    excerpt = excerpt.strip()
    if len(excerpt) > max_chars:
        excerpt = excerpt[:max_chars].rstrip() + "…"
    return excerpt


class MockLLM(LLMClient):
    """Offline, deterministic demo agent brain.

    It follows the same protocol as a real tool-calling model: first request a
    knowledge-base search, then write an extractive answer with the returned
    citation markers. This makes the entire agent/SSE pipeline runnable without
    any API key. It is deliberately simple and is not a replacement for an LLM.
    """

    def __init__(self, settings: Settings) -> None:
        self.delay = settings.mock_stream_delay
        self.default_top_k = settings.rag_top_k

    @staticmethod
    def _usage(messages: Sequence[dict[str, Any]], answer: str) -> dict[str, int]:
        prompt_tokens = sum(
            estimate_tokens(str(message.get("content") or "")) for message in messages
        )
        completion_tokens = estimate_tokens(answer) if answer else 1
        return {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        }

    @staticmethod
    def _last_user(messages: Sequence[dict[str, Any]]) -> str:
        for message in reversed(messages):
            if message.get("role") == "user" and message.get("content"):
                return str(message["content"]).strip()
        return ""

    @staticmethod
    def _tool_payloads(messages: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        payloads: list[dict[str, Any]] = []
        for message in reversed(messages):
            if message.get("role") == "assistant" and message.get("tool_calls"):
                break
            if message.get("role") != "tool":
                continue
            try:
                payload = json.loads(str(message.get("content") or ""))
                if isinstance(payload, dict):
                    payloads.append(payload)
            except json.JSONDecodeError:
                continue
        payloads.reverse()
        return payloads

    async def stream_chat(
        self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]
    ) -> AsyncIterator[LLMEvent]:
        question = self._last_user(messages)
        has_tool_result = bool(messages) and messages[-1].get("role") == "tool"

        if (
            _SMALL_TALK_RE.match(question)
            and not has_tool_result
            and "search_knowledge_base" in _tool_names(tools)
        ):
            answer = (
                "你好，我是 AskMyDocs 知识库助手。上传文档后，我会先检索当前知识库，"
                "再给出带引用编号的回答，你可以点击引用查看原文片段。"
            )
            answer += (
                "\n\n当前运行在零密钥演示模式。"
                "配置真实对话模型与向量模型后，可以体验完整的语义问答。"
            )
            usage = self._usage(messages, answer)
            for offset in range(0, len(answer), 14):
                yield LLMEvent(content=answer[offset : offset + 14])
                if self.delay:
                    await asyncio.sleep(self.delay)
            yield LLMEvent(finish_reason="stop", usage=usage)
            return

        if tools and not has_tool_result and "search_knowledge_base" in _tool_names(tools):
            query = question[:500] or question
            arguments = json.dumps(
                {"query": query, "top_k": self.default_top_k}, ensure_ascii=False
            )
            yield LLMEvent(
                tool_calls=[
                    ToolCallDelta(
                        index=0,
                        id=f"call_mock_{uuid4().hex[:16]}",
                        name="search_knowledge_base",
                        arguments=arguments,
                    )
                ],
                finish_reason="tool_calls",
                usage=self._usage(messages, ""),
            )
            return

        payloads = self._tool_payloads(messages)
        results: list[dict[str, Any]] = []
        for payload in payloads:
            items = payload.get("results")
            if isinstance(items, list):
                results.extend(item for item in items if isinstance(item, dict))

        if not results:
            answer = (
                "知识库里暂时没有检索到与这个问题相关的内容。"
                "可以换一种更具体的问法，或先上传包含相关信息的文档后再试。"
            )
        else:
            lines = ["根据当前知识库的检索结果："]
            for result in results[:3]:
                citation_no = result.get("citation_no") or result.get("citation")
                quote = _best_excerpt(str(result.get("content") or ""), question)
                if not quote or citation_no is None:
                    continue
                title = str(result.get("document_title") or "未命名文档")
                locator = str(result.get("locator") or "文档片段")
                lines.append(f"- 《{title}》· {locator}：{quote} [{citation_no}]")
            if len(lines) == 1:
                answer = "知识库里没有检索到可以直接回答这个问题的内容。"
            else:
                answer = "\n".join(lines)
                answer += (
                    "\n\n以上内容由检索片段自动摘录整理。当前为零密钥演示模式，点击引用可核对原文。"
                )

        usage = self._usage(messages, answer)
        for offset in range(0, len(answer), 12):
            yield LLMEvent(content=answer[offset : offset + 12])
            if self.delay:
                await asyncio.sleep(self.delay)
        yield LLMEvent(finish_reason="stop", usage=usage)


def _tool_names(tools: Sequence[dict[str, Any]]) -> set[str]:
    names: set[str] = set()
    for tool in tools:
        function = tool.get("function") if isinstance(tool, dict) else None
        name = function.get("name") if isinstance(function, dict) else None
        if name:
            names.add(str(name))
    return names


def create_llm_client(settings: Settings) -> LLMClient:
    if settings.llm_provider == "openai":
        return OpenAICompatibleLLM(settings)
    return MockLLM(settings)

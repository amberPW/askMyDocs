from __future__ import annotations

import copy
import json
from collections.abc import AsyncIterator, Sequence
from typing import Any
from uuid import uuid4

import pytest

from app.services.agent import (
    AgentEvent,
    RunAccumulator,
    RunCancelled,
    RunControl,
    run_agent,
)
from app.services.embeddings import EmbeddingError
from app.services.llm import LLMClient, LLMEvent, ToolCallDelta
from app.services.retrieval import SearchResult


def make_result(
    *,
    title: str = "员工手册",
    content: str = "员工每年享有 10 天带薪年假，需提前三天申请。",
    score: float = 0.91,
    section: str | None = "假期政策",
    page: int | None = None,
) -> SearchResult:
    return SearchResult(
        chunk_id=uuid4(),
        document_id=uuid4(),
        document_title=title,
        content=content,
        score=score,
        section=section,
        page_start=page,
        page_end=page,
    )


Script = Any


class ScriptedLLM(LLMClient):
    def __init__(self, script: Sequence[Script]) -> None:
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []

    async def stream_chat(
        self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]
    ) -> AsyncIterator[LLMEvent]:
        self.calls.append(
            {"messages": copy.deepcopy(list(messages)), "tools": copy.deepcopy(list(tools))}
        )
        item = self.script[min(len(self.calls) - 1, len(self.script) - 1)]
        events = item(messages, tools) if callable(item) else item
        for event in events:
            yield event


def search_tool_call(
    query: str = "年假有多少天？",
    *,
    call_id: str = "call_search_1",
    arguments: str | None = None,
    split: bool = False,
) -> list[LLMEvent]:
    raw = (
        arguments
        if arguments is not None
        else json.dumps({"query": query, "top_k": 2}, ensure_ascii=False)
    )
    if split:
        midpoint = len(raw) // 2
        return [
            LLMEvent(
                tool_calls=[
                    ToolCallDelta(
                        index=0,
                        id=call_id,
                        name="search_knowledge_base",
                        arguments=raw[:midpoint],
                    )
                ]
            ),
            LLMEvent(
                tool_calls=[ToolCallDelta(index=0, arguments=raw[midpoint:])],
                finish_reason="tool_calls",
            ),
        ]
    return [
        LLMEvent(
            tool_calls=[
                ToolCallDelta(
                    index=0,
                    id=call_id,
                    name="search_knowledge_base",
                    arguments=raw,
                )
            ],
            finish_reason="tool_calls",
        )
    ]


async def collect(iterator: AsyncIterator[AgentEvent]) -> list[AgentEvent]:
    return [event async for event in iterator]


def new_run(settings, *, run_id: str = "run-test") -> tuple[RunControl, RunAccumulator]:
    return RunControl(run_id), RunAccumulator(run_id)


@pytest.mark.asyncio
async def test_agent_executes_tool_call_and_streams_cited_answer(make_settings) -> None:
    settings = make_settings()
    results = [
        make_result(),
        make_result(
            title="考勤制度", content="迟到超过 30 分钟按旷工处理。", score=0.62, section="考勤"
        ),
    ]
    search_calls: list[tuple[str, int]] = []

    async def search(query: str, top_k: int) -> list[SearchResult]:
        search_calls.append((query, top_k))
        return results

    def first(
        messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]
    ) -> list[LLMEvent]:
        assert len(tools) == 1
        assert tools[0]["function"]["name"] == "search_knowledge_base"
        assert messages[0]["role"] == "system"
        assert messages[-1] == {"role": "user", "content": "年假有多少天？"}
        return search_tool_call(split=True)

    def second(
        messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]
    ) -> list[LLMEvent]:
        assert tools
        assert messages[-2]["role"] == "assistant"
        assert messages[-2]["tool_calls"][0]["function"]["name"] == "search_knowledge_base"
        assert messages[-1]["role"] == "tool"
        payload = json.loads(messages[-1]["content"])
        assert [item["citation_no"] for item in payload["results"]] == [1, 2]
        return [
            LLMEvent(content="员工每年享有 "),
            LLMEvent(content="10 天带薪年假 [1]。"),
            LLMEvent(
                finish_reason="stop",
                usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
            ),
        ]

    llm = ScriptedLLM([first, second])
    control, accumulator = new_run(settings)
    events = await collect(
        run_agent(
            llm=llm,
            search_fn=search,
            history=[{"role": "user", "content": "年假有多少天？"}],
            kb_name="人事制度",
            settings=settings,
            control=control,
            accumulator=accumulator,
        )
    )

    assert [event.type for event in events] == [
        "agent.step",
        "tool.started",
        "tool.completed",
        "agent.step",
        "message.delta",
        "message.delta",
    ]
    assert search_calls == [("年假有多少天？", 2)]
    assert events[0].data == {"step": 1, "max_steps": 3}
    assert events[1].data["query"] == "年假有多少天？"
    assert events[2].data["result_count"] == 2
    assert [c["citation_no"] for c in events[2].data["citations"]] == [1, 2]
    assert accumulator.content() == "员工每年享有 10 天带薪年假 [1]。"
    assert accumulator.trace == [
        {
            "step": 1,
            "tool": "search_knowledge_base",
            "query": "年假有多少天？",
            "top_k": 2,
            "result_count": 2,
            "citation_nos": [1, 2],
            "duration_ms": accumulator.trace[0]["duration_ms"],
        }
    ]
    used = accumulator.used_citations()
    assert len(used) == 1
    assert used[0]["citation_no"] == 1
    assert used[0]["document_title"] == "员工手册"
    assert used[0]["locator"] == "假期政策"
    assert used[0]["score"] == 0.91
    assert accumulator.usage == {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}
    assert accumulator.steps == 2
    assert len(llm.calls) == 2


@pytest.mark.asyncio
async def test_agent_returns_direct_answer_without_tool_call(make_settings) -> None:
    settings = make_settings()
    llm = ScriptedLLM(
        [
            [
                LLMEvent(content="你好，我是 AskMyDocs。"),
                LLMEvent(finish_reason="stop", usage={"total_tokens": 12}),
            ]
        ]
    )
    control, accumulator = new_run(settings)
    searched = False

    async def search(query: str, top_k: int) -> list[SearchResult]:
        nonlocal searched
        searched = True
        return []

    events = await collect(
        run_agent(
            llm=llm,
            search_fn=search,
            history=[{"role": "user", "content": "你好"}],
            kb_name="默认知识库",
            settings=settings,
            control=control,
            accumulator=accumulator,
        )
    )
    assert [event.type for event in events] == ["agent.step", "message.delta"]
    assert searched is False
    assert accumulator.content() == "你好，我是 AskMyDocs。"
    assert accumulator.trace == []
    assert accumulator.used_citations() == []
    assert accumulator.usage == {"total_tokens": 12}


@pytest.mark.asyncio
async def test_agent_resets_narration_before_tool_call(make_settings) -> None:
    settings = make_settings()

    async def search(query: str, top_k: int) -> list[SearchResult]:
        return [make_result()]

    first = [
        LLMEvent(content="我先查一下知识库。"),
        *search_tool_call(arguments=json.dumps({"query": "年假"}, ensure_ascii=False)),
    ]
    second = [LLMEvent(content="最终答案 [1]。"), LLMEvent(finish_reason="stop")]
    llm = ScriptedLLM([first, second])
    control, accumulator = new_run(settings)
    events = await collect(
        run_agent(
            llm=llm,
            search_fn=search,
            history=[{"role": "user", "content": "年假？"}],
            kb_name="KB",
            settings=settings,
            control=control,
            accumulator=accumulator,
        )
    )
    types = [event.type for event in events]
    assert "message.reset" in types
    assert types.index("message.delta") < types.index("message.reset")
    assert accumulator.content() == "最终答案 [1]。"
    assert len(accumulator.used_citations()) == 1


@pytest.mark.asyncio
async def test_agent_surfaces_invalid_tool_arguments_and_continues(make_settings) -> None:
    settings = make_settings()
    called = False

    async def search(query: str, top_k: int) -> list[SearchResult]:
        nonlocal called
        called = True
        return []

    llm = ScriptedLLM(
        [
            search_tool_call(arguments='{"query": '),
            [LLMEvent(content="检索参数有误，我无法完成查询。"), LLMEvent(finish_reason="stop")],
        ]
    )
    control, accumulator = new_run(settings)
    events = await collect(
        run_agent(
            llm=llm,
            search_fn=search,
            history=[{"role": "user", "content": "年假"}],
            kb_name="KB",
            settings=settings,
            control=control,
            accumulator=accumulator,
        )
    )
    completed = next(event for event in events if event.type == "tool.completed")
    assert completed.data["error"]
    assert completed.data["result_count"] == 0
    assert called is False
    assert accumulator.trace[0]["error"]
    assert accumulator.content() == "检索参数有误，我无法完成查询。"
    tool_message = json.loads(llm.calls[1]["messages"][-1]["content"])
    assert tool_message["error"]


@pytest.mark.asyncio
async def test_agent_turns_search_exception_into_tool_error(make_settings) -> None:
    settings = make_settings()

    async def search(query: str, top_k: int) -> list[SearchResult]:
        raise EmbeddingError("嵌入模型暂时不可用")

    llm = ScriptedLLM(
        [
            search_tool_call(),
            [LLMEvent(content="知识库检索暂时失败。"), LLMEvent(finish_reason="stop")],
        ]
    )
    control, accumulator = new_run(settings)
    events = await collect(
        run_agent(
            llm=llm,
            search_fn=search,
            history=[{"role": "user", "content": "年假"}],
            kb_name="KB",
            settings=settings,
            control=control,
            accumulator=accumulator,
        )
    )
    completed = next(event for event in events if event.type == "tool.completed")
    assert completed.data["error"] == "嵌入模型暂时不可用"
    assert accumulator.trace[0]["error"] == "嵌入模型暂时不可用"
    assert accumulator.content() == "知识库检索暂时失败。"


@pytest.mark.asyncio
async def test_agent_deduplicates_chunks_across_searches(make_settings) -> None:
    settings = make_settings()
    shared = make_result()
    search_count = 0

    async def search(query: str, top_k: int) -> list[SearchResult]:
        nonlocal search_count
        search_count += 1
        return (
            [shared, make_result(content="另一段内容", score=0.5)]
            if search_count == 1
            else [shared]
        )

    llm = ScriptedLLM(
        [
            search_tool_call("年假", call_id="call_1"),
            search_tool_call("年假 申请", call_id="call_2"),
            [LLMEvent(content="年假政策见 [1]。"), LLMEvent(finish_reason="stop")],
        ]
    )
    control, accumulator = new_run(settings)
    events = await collect(
        run_agent(
            llm=llm,
            search_fn=search,
            history=[{"role": "user", "content": "年假怎么申请？"}],
            kb_name="KB",
            settings=settings,
            control=control,
            accumulator=accumulator,
        )
    )
    completed = [event for event in events if event.type == "tool.completed"]
    assert len(completed) == 2
    assert [c["citation_no"] for c in completed[0].data["citations"]] == [1, 2]
    assert completed[1].data["citations"] == []
    assert completed[1].data["trace"]["citation_nos"] == [1]
    second_payload = json.loads(llm.calls[2]["messages"][-1]["content"])
    assert second_payload["results"][0]["citation_no"] == 1
    assert search_count == 2
    assert len(accumulator.used_citations()) == 1
    assert accumulator.used_citations()[0]["citation_no"] == 1


@pytest.mark.asyncio
async def test_agent_forces_final_synthesis_after_max_steps(make_settings) -> None:
    settings = make_settings(agent_max_steps=1)

    async def search(query: str, top_k: int) -> list[SearchResult]:
        return [make_result()]

    llm = ScriptedLLM(
        [
            search_tool_call(),
            [LLMEvent(content="最多检索一次，答案是 10 天 [1]。"), LLMEvent(finish_reason="stop")],
        ]
    )
    control, accumulator = new_run(settings)
    events = await collect(
        run_agent(
            llm=llm,
            search_fn=search,
            history=[{"role": "user", "content": "年假"}],
            kb_name="KB",
            settings=settings,
            control=control,
            accumulator=accumulator,
        )
    )
    assert len(llm.calls) == 2
    assert llm.calls[1]["tools"] == []
    assert "已达到本轮检索步数上限" in llm.calls[1]["messages"][-1]["content"]
    assert any(event.type == "agent.step" and event.data.get("final") for event in events)
    assert accumulator.content() == "最多检索一次，答案是 10 天 [1]。"
    assert accumulator.used_citations()[0]["citation_no"] == 1


@pytest.mark.asyncio
async def test_agent_honors_cooperative_cancellation(make_settings) -> None:
    settings = make_settings()
    llm = ScriptedLLM([[LLMEvent(content="不应被输出"), LLMEvent(finish_reason="stop")]])

    async def search(query: str, top_k: int) -> list[SearchResult]:
        return []

    control, accumulator = new_run(settings)
    control.cancel()
    with pytest.raises(RunCancelled):
        await collect(
            run_agent(
                llm=llm,
                search_fn=search,
                history=[{"role": "user", "content": "问题"}],
                kb_name="KB",
                settings=settings,
                control=control,
                accumulator=accumulator,
            )
        )
    assert llm.calls == []
    assert accumulator.content() == ""

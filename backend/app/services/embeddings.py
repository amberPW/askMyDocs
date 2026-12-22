"""Embedding providers: OpenAI-compatible HTTP API and a deterministic hash demo."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import re
from collections import Counter
from collections.abc import Sequence
from typing import Protocol

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

_WORD_RE = re.compile(r"[A-Za-z0-9_]{2,}")
_CJK_RUN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")


class EmbeddingError(RuntimeError):
    """Embedding request failed; the message is safe to show in the UI."""


class EmbeddingClient(Protocol):
    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


def _describe_http_error(status_code: int, body: str) -> str:
    detail = ""
    try:
        payload = httpx.Response(status_code, text=body).json()
        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, dict):
                detail = str(error.get("message") or error.get("code") or "")
            elif error:
                detail = str(error)
            detail = detail or str(payload.get("message") or payload.get("detail") or "")
    except Exception:
        detail = body
    detail = re.sub(r"\s+", " ", detail).strip()[:240]
    suffix = f"：{detail}" if detail else ""
    return f"Embedding 服务请求失败（HTTP {status_code}）{suffix}"


class HashEmbeddingClient:
    """Feature-hashing embeddings for offline demos and tests. Not semantic AI."""

    def __init__(self, dimension: int = 1024) -> None:
        if dimension <= 0:
            raise ValueError("dimension 必须大于 0")
        self.dimension = dimension

    @staticmethod
    def _features(text: str) -> Counter[str]:
        features: Counter[str] = Counter()
        lowered = text.lower()
        for word in _WORD_RE.findall(lowered):
            features[f"w:{word}"] += 1
        for run in _CJK_RUN_RE.findall(lowered):
            if len(run) == 1:
                features[f"u:{run}"] += 1
            else:
                for ngram_size in (2, 3):
                    for index in range(len(run) - ngram_size + 1):
                        features[f"c{ngram_size}:{run[index : index + ngram_size]}"] += 1
        return features

    def embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for feature, count in self._features(text).items():
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=16).digest()
            index = int.from_bytes(digest[:8], "big") % self.dimension
            sign = 1.0 if digest[8] & 1 else -1.0
            weight = 1.0 + math.log(count)
            vector[index] += sign * weight
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0.0:
            # Keep zero vectors representable as unit vectors for cosine search.
            vector[0] = 1.0
            return vector
        return [value / norm for value in vector]

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.embed_one(text) for text in texts]


class OpenAIEmbeddingClient:
    """Calls an OpenAI-compatible ``POST /embeddings`` endpoint."""

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.embedding_base_url.rstrip("/")
        self.api_key = settings.embedding_api_key.strip()
        self.model = settings.embedding_model
        self.dimension = settings.embedding_dim
        self.batch_size = settings.embedding_batch_size
        self.timeout = settings.embedding_timeout_seconds
        self.max_retries = settings.embedding_max_retries

    def _validate(self, vectors: list[list[float]], expected_count: int) -> None:
        if len(vectors) != expected_count:
            raise EmbeddingError(
                f"Embedding 服务返回了 {len(vectors)} 个向量，期望 {expected_count} 个"
            )
        for vector in vectors:
            if len(vector) != self.dimension:
                raise EmbeddingError(
                    f"向量维度不匹配：返回 {len(vector)} 维，"
                    f"配置为 EMBEDDING_DIM={self.dimension}。"
                    "请将 EMBEDDING_DIM 改为模型实际维度并重建数据库。"
                )
            if not all(
                isinstance(value, (int, float)) and math.isfinite(value) for value in vector
            ):
                raise EmbeddingError("Embedding 服务返回了非法向量值")

    async def _request_batch(
        self, client: httpx.AsyncClient, batch: list[str]
    ) -> list[list[float]]:
        url = f"{self.base_url}/embeddings"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {"model": self.model, "input": batch}
        last_error: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                response = await client.post(
                    url, headers=headers, json=payload, timeout=self.timeout
                )
                if response.status_code >= 400:
                    message = _describe_http_error(response.status_code, response.text)
                    if (
                        response.status_code in {429, 500, 502, 503, 504}
                        and attempt < self.max_retries
                    ):
                        last_error = EmbeddingError(message)
                        await asyncio.sleep(0.8 * (2**attempt))
                        continue
                    raise EmbeddingError(message)

                data = response.json()
                items = data.get("data") if isinstance(data, dict) else None
                if not isinstance(items, list):
                    raise EmbeddingError("Embedding 服务返回格式不正确（缺少 data 字段）")
                items = sorted(
                    items,
                    key=lambda item: item.get("index", 0) if isinstance(item, dict) else 0,
                )
                vectors: list[list[float]] = []
                for item in items:
                    embedding = item.get("embedding") if isinstance(item, dict) else None
                    if not isinstance(embedding, list):
                        raise EmbeddingError("Embedding 服务返回格式不正确（缺少 embedding 字段）")
                    vectors.append(embedding)
                self._validate(vectors, len(batch))
                return vectors
            except EmbeddingError:
                raise
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(0.8 * (2**attempt))
                    continue
                raise EmbeddingError(
                    "无法连接 Embedding 服务，请检查 EMBEDDING_BASE_URL、网络或本地模型服务。"
                ) from exc
            except (ValueError, KeyError, TypeError) as exc:
                raise EmbeddingError("Embedding 服务返回了无法解析的响应") from exc

        raise EmbeddingError("Embedding 服务暂时不可用") from last_error

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        if not self.api_key:
            raise EmbeddingError("尚未配置 EMBEDDING_API_KEY，无法调用向量模型")

        all_vectors: list[list[float]] = []
        limits = httpx.Limits(max_connections=4, max_keepalive_connections=2)
        async with httpx.AsyncClient(limits=limits) as client:
            for offset in range(0, len(texts), self.batch_size):
                batch = list(texts[offset : offset + self.batch_size])
                all_vectors.extend(await self._request_batch(client, batch))
        return all_vectors


def create_embedding_client(settings: Settings) -> EmbeddingClient:
    if settings.embedding_provider == "openai":
        return OpenAIEmbeddingClient(settings)
    return HashEmbeddingClient(settings.embedding_dim)


def embedding_input(title: str, section: str | None, content: str) -> str:
    header = title.strip()
    if section:
        header = f"{header} / {section}"
    return f"{header}\n{content}"

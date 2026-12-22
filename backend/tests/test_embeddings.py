from __future__ import annotations

import math

import pytest

from app.services.embeddings import (
    EmbeddingError,
    HashEmbeddingClient,
    OpenAIEmbeddingClient,
    embedding_input,
)
from app.services.retrieval import format_locator


def cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))


def test_hash_embeddings_are_deterministic_normalized_and_useful() -> None:
    client = HashEmbeddingClient(256)
    first = client.embed_one("员工每年享有 10 天带薪年假，需要提前申请。")
    again = client.embed_one("员工每年享有 10 天带薪年假，需要提前申请。")
    related = client.embed_one("年假有多少天？怎么申请年假？")
    unrelated = client.embed_one("Kubernetes pod scheduling and ingress routing")

    assert first == again
    assert len(first) == 256
    assert math.isclose(math.sqrt(sum(value * value for value in first)), 1.0, rel_tol=1e-9)
    assert cosine(first, related) > cosine(first, unrelated)
    assert cosine(first, related) > 0


@pytest.mark.asyncio
async def test_hash_embeddings_return_one_vector_per_input() -> None:
    client = HashEmbeddingClient(32)
    vectors = await client.embed(["a", "b", "c"])
    assert len(vectors) == 3
    assert all(len(vector) == 32 for vector in vectors)
    assert client.embed_one("")[0] == 1.0
    assert await client.embed([]) == []


def test_embedding_input_includes_title_and_section() -> None:
    assert embedding_input("员工手册", "假期政策", "正文") == "员工手册 / 假期政策\n正文"
    assert embedding_input("员工手册", None, "正文") == "员工手册\n正文"


def test_openai_embedding_client_requires_key(make_settings) -> None:
    settings = make_settings(embedding_provider="openai", embedding_api_key="", embedding_dim=64)
    client = OpenAIEmbeddingClient(settings)
    with pytest.raises(EmbeddingError, match="EMBEDDING_API_KEY"):
        __import__("asyncio").run(client.embed(["hello"]))


def test_format_locator_combines_pages_and_section() -> None:
    assert format_locator(None, None, None) == "文档片段"
    assert format_locator("假期政策", 3, 3) == "第 3 页 · 假期政策"
    assert format_locator(None, 2, 5) == "第 2–5 页"
    assert format_locator("申请流程", None, None) == "申请流程"

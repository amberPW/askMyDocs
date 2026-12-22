from __future__ import annotations

import json
from uuid import uuid4

from app.services.agent import CitationRegistry, RunAccumulator
from app.services.chat_runtime import sse_encode
from app.services.retrieval import SearchResult


def test_sse_encode_produces_single_data_line_and_unicode() -> None:
    frame = sse_encode("message.delta", {"delta": "第一行\n第二行 [1]"})
    assert frame.startswith("event: message.delta\ndata: ")
    assert frame.endswith("\n\n")
    data_lines = [line for line in frame.split("\n") if line.startswith("data: ")]
    assert len(data_lines) == 1
    payload = json.loads(data_lines[0][len("data: ") :])
    assert payload == {"delta": "第一行\n第二行 [1]"}
    assert "第一行" in frame


def test_citation_registry_deduplicates_and_only_returns_cited_entries() -> None:
    registry = CitationRegistry()
    result_one = SearchResult(
        chunk_id=uuid4(),
        document_id=uuid4(),
        document_title="手册",
        content="片段一",
        score=0.5,
        section="一",
    )
    result_two = SearchResult(
        chunk_id=uuid4(),
        document_id=uuid4(),
        document_title="手册",
        content="片段二",
        score=0.4,
        section="二",
    )
    first, is_new = registry.register(result_one)
    again, is_new_again = registry.register(result_one)
    second, _ = registry.register(result_two)
    assert is_new is True
    assert is_new_again is False
    assert first.citation_no == again.citation_no == 1
    assert second.citation_no == 2
    used = registry.used_in("请看 [2] 和 [99]，再看 [2] 以及 [1]")
    assert [citation.citation_no for citation in used] == [1, 2]

    accumulator = RunAccumulator(run_id="r")
    accumulator.registry = registry
    accumulator.content_parts.extend(["引用 ", "[2]。"])
    assert accumulator.content() == "引用 [2]。"
    assert [item["citation_no"] for item in accumulator.used_citations()] == [2]

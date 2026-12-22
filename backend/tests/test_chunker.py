from __future__ import annotations

import pytest

from app.services.chunker import build_chunks, estimate_tokens, split_text
from app.services.document_parser import TextBlock


def test_split_text_respects_window_and_overlap() -> None:
    text = "".join(
        f"第{i}段：这是关于年假制度与申请流程的说明。" + "内容" * 12 + "\n" for i in range(12)
    )
    source = text.strip()
    chunks = split_text(text, chunk_size=160, chunk_overlap=36)
    assert len(chunks) > 3
    for start, end, piece in chunks:
        assert 0 <= start < end <= len(source)
        assert len(piece) <= 160
        assert source[start:end].strip() == piece
    assert chunks[0][0] == 0
    assert chunks[-1][1] == len(source)
    for previous, current in zip(chunks, chunks[1:], strict=False):
        assert current[0] < previous[1]
        assert previous[1] - current[0] <= 36
        assert current[1] > previous[1]


def test_split_text_short_text_and_empty() -> None:
    assert split_text("  简短内容  ", 100, 10) == [(0, 4, "简短内容")]
    assert split_text("   ", 100, 10) == []


@pytest.mark.parametrize(
    ("chunk_size", "chunk_overlap"),
    [(0, 0), (100, 100), (100, 120), (100, -1)],
)
def test_split_text_rejects_invalid_parameters(chunk_size: int, chunk_overlap: int) -> None:
    with pytest.raises(ValueError):
        split_text("一些文本", chunk_size, chunk_overlap)


def test_build_chunks_groups_by_page_and_section() -> None:
    blocks = [
        TextBlock(text="第一页第一节的第一段。" + "甲" * 60, page=1, section="总则"),
        TextBlock(text="第一页第一节的第二段。" + "乙" * 70, page=1, section="总则"),
        TextBlock(text="第一页第二节只有一个段落。" + "丙" * 30, page=1, section="附则"),
        TextBlock(text="第二页第一节。" + "丁" * 90, page=2, section="总则"),
    ]
    chunks = build_chunks(blocks, chunk_size=120, chunk_overlap=20)
    assert chunks
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))
    assert all(len(chunk.content) <= 120 for chunk in chunks)
    assert all(chunk.token_count > 0 for chunk in chunks)
    assert {(chunk.page_start, chunk.section) for chunk in chunks} == {
        (1, "总则"),
        (1, "附则"),
        (2, "总则"),
    }
    general_page_one = [
        chunk for chunk in chunks if chunk.page_start == 1 and chunk.section == "总则"
    ]
    assert len(general_page_one) >= 2
    assert "第一段" in general_page_one[0].content
    assert all(chunk.page_end == chunk.page_start for chunk in chunks)


def test_build_chunks_skips_empty_blocks() -> None:
    assert (
        build_chunks([TextBlock(text="   "), TextBlock(text="")], chunk_size=100, chunk_overlap=10)
        == []
    )
    chunks = build_chunks(
        [TextBlock(text="有效内容", page=3, section="流程")], chunk_size=100, chunk_overlap=10
    )
    assert len(chunks) == 1
    assert chunks[0].page_start == 3
    assert chunks[0].page_end == 3
    assert chunks[0].section == "流程"


def test_estimate_tokens_counts_multilingual_text() -> None:
    assert estimate_tokens("hello world") >= 2
    assert estimate_tokens("年假制度") == 4
    assert estimate_tokens("") == 1

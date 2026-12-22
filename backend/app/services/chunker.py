"""Deterministic, section-aware chunking with character overlap."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import groupby
from typing import Any

from app.services.document_parser import TextBlock

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_WORD_RE = re.compile(r"[A-Za-z0-9_]+")
_OTHER_RE = re.compile(r"[^\sA-Za-z0-9_\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")

# Higher-priority separators are tried first; within one separator we pick the
# right-most occurrence to keep chunks reasonably full.
_BREAK_SEPARATORS = (
    "\n\n",
    "\n",
    "。",
    "！",
    "？",
    "；",
    ". ",
    "! ",
    "? ",
    "; ",
    "，",
    ", ",
    " ",
)


@dataclass(slots=True)
class ChunkDraft:
    chunk_index: int
    content: str
    token_count: int
    page_start: int | None = None
    page_end: int | None = None
    section: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)


def estimate_tokens(text: str) -> int:
    """Cheap multilingual token estimate for display (not billing)."""
    cjk = len(_CJK_RE.findall(text))
    words = len(_WORD_RE.findall(text))
    other = len(_OTHER_RE.findall(text))
    return max(1, cjk + int(words * 1.3 + 0.999) + int(other * 0.3 + 0.999))


def _choose_break(text: str, start: int, end: int, chunk_size: int) -> int:
    if end >= len(text):
        return len(text)
    minimum = start + max(1, int(chunk_size * 0.6))
    if minimum >= end:
        return end
    for separator in _BREAK_SEPARATORS:
        position = text.rfind(separator, minimum, end)
        if position != -1:
            candidate = position + len(separator)
            if start < candidate <= end:
                return candidate
    return end


def split_text(text: str, chunk_size: int, chunk_overlap: int) -> list[tuple[int, int, str]]:
    """Split one logical block into overlapping, boundary-aware windows.

    Returns ``(start, end, text)`` tuples where offsets refer to the stripped
    working text (leading/trailing whitespace is discarded before windowing).
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size 必须大于 0")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap 必须满足 0 <= overlap < chunk_size")
    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [(0, len(text), text)]

    pieces: list[tuple[int, int, str]] = []
    start = 0
    length = len(text)
    while start < length:
        raw_end = min(start + chunk_size, length)
        end = _choose_break(text, start, raw_end, chunk_size)
        if end <= start:
            end = raw_end
        piece = text[start:end].strip()
        if piece:
            pieces.append((start, end, piece))
        if end >= length:
            break
        next_start = max(end - chunk_overlap, start + 1)
        while next_start < end and text[next_start].isspace():
            next_start += 1
        start = next_start
    return pieces


def build_chunks(
    blocks: list[TextBlock], *, chunk_size: int = 800, chunk_overlap: int = 120
) -> list[ChunkDraft]:
    """Group adjacent blocks by page+section, then window each group."""
    if chunk_size <= 0 or chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("切片参数无效：需要 chunk_size > chunk_overlap >= 0")

    drafts: list[ChunkDraft] = []
    valid_blocks = [block for block in blocks if block.text and block.text.strip()]
    for (page, section_key), group in groupby(
        valid_blocks, key=lambda block: (block.page, block.section or "")
    ):
        group_blocks = list(group)
        combined = "\n\n".join(block.text.strip() for block in group_blocks)
        section = section_key or None
        for start, end, piece in split_text(combined, chunk_size, chunk_overlap):
            drafts.append(
                ChunkDraft(
                    chunk_index=len(drafts),
                    content=piece,
                    token_count=estimate_tokens(piece),
                    page_start=page,
                    page_end=page,
                    section=section[:500] if section else None,
                    meta={"char_start": start, "char_end": end},
                )
            )
    return drafts

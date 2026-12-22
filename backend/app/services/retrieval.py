"""Single-route semantic retrieval backed by pgvector cosine distance."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.models import Chunk, Document
from app.services.embeddings import EmbeddingClient, EmbeddingError


def format_locator(section: str | None, page_start: int | None, page_end: int | None) -> str:
    parts: list[str] = []
    if page_start is not None:
        if page_end is not None and page_end != page_start:
            parts.append(f"第 {page_start}–{page_end} 页")
        else:
            parts.append(f"第 {page_start} 页")
    elif page_end is not None:
        parts.append(f"第 {page_end} 页")
    if section:
        parts.append(section)
    return " · ".join(parts) if parts else "文档片段"


@dataclass(slots=True)
class SearchResult:
    chunk_id: UUID
    document_id: UUID
    document_title: str
    content: str
    score: float
    section: str | None = None
    page_start: int | None = None
    page_end: int | None = None

    @property
    def locator(self) -> str:
        return format_locator(self.section, self.page_start, self.page_end)


async def search_chunks(
    session: AsyncSession,
    *,
    kb_id: UUID,
    query_embedding: list[float],
    top_k: int,
    min_score: float,
) -> list[SearchResult]:
    """Run the only retrieval route in AskMyDocs: pgvector cosine ANN search.

    There is deliberately no lexical/BM25 branch and no result fusion. The HNSW
    index (created in 001_init.sql) uses ``vector_cosine_ops``.
    """
    distance = Chunk.embedding.cosine_distance(query_embedding).label("distance")
    score = (1 - distance).label("score")
    statement = (
        select(
            Chunk.id,
            Chunk.document_id,
            Chunk.content,
            Chunk.section,
            Chunk.page_start,
            Chunk.page_end,
            Document.title.label("document_title"),
            score,
        )
        .join(Document, Document.id == Chunk.document_id)
        .where(
            Chunk.kb_id == kb_id,
            Document.kb_id == kb_id,
            Document.status == "ready",
        )
        .order_by(distance.asc())
        .limit(top_k)
    )
    rows = (await session.execute(statement)).all()
    results: list[SearchResult] = []
    for row in rows:
        similarity = max(-1.0, min(1.0, float(row.score)))
        if similarity < min_score:
            continue
        results.append(
            SearchResult(
                chunk_id=row.id,
                document_id=row.document_id,
                document_title=row.document_title,
                content=row.content,
                score=similarity,
                section=row.section,
                page_start=row.page_start,
                page_end=row.page_end,
            )
        )
    return results


class RetrievalService:
    def __init__(
        self, session: AsyncSession, embedder: EmbeddingClient, settings: Settings
    ) -> None:
        self.session = session
        self.embedder = embedder
        self.settings = settings

    async def search(
        self, kb_id: UUID, query: str, *, top_k: int | None = None, min_score: float | None = None
    ) -> list[SearchResult]:
        limit = top_k or self.settings.rag_top_k
        limit = max(1, min(limit, self.settings.rag_tool_max_top_k))
        threshold = self.settings.rag_min_score if min_score is None else min_score
        if (
            min_score is None
            and self.settings.embedding_provider == "hash"
            and self.settings.rag_min_score > 0.08
        ):
            # Feature hashing has much lower cosine magnitudes than real
            # embedding models. Keep the zero-key demo usable without changing
            # the threshold used by semantic models.
            threshold = 0.08
        vectors = await self.embedder.embed([query])
        if len(vectors) != 1:
            raise EmbeddingError("Embedding 服务未返回查询向量")
        vector = vectors[0]
        if len(vector) != self.settings.embedding_dim:
            raise EmbeddingError(
                f"查询向量维度为 {len(vector)}，配置为 {self.settings.embedding_dim}"
            )
        return await search_chunks(
            self.session,
            kb_id=kb_id,
            query_embedding=vector,
            top_k=limit,
            min_score=threshold,
        )

"""Background document ingestion: parse -> chunk -> embed -> persist."""

from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from sqlalchemy import delete, select, update

from app.config import get_settings
from app.database import async_session_factory
from app.models import Chunk, Document, utcnow
from app.services.chunker import build_chunks
from app.services.document_parser import DocumentParseError, parse_document
from app.services.embeddings import (
    EmbeddingError,
    create_embedding_client,
    embedding_input,
)

logger = logging.getLogger(__name__)

_ingest_tasks: set[asyncio.Task[None]] = set()


def schedule_ingestion(document_id: UUID) -> asyncio.Task[None]:
    """Schedule ingestion on the running loop without blocking the HTTP response."""
    task = asyncio.create_task(ingest_document(document_id), name=f"ingest:{document_id}")
    _ingest_tasks.add(task)

    def _on_done(done: asyncio.Task[None]) -> None:
        _ingest_tasks.discard(done)
        if done.cancelled():
            return
        error = done.exception()
        if error is not None:
            logger.error("Unhandled ingestion error for %s", document_id, exc_info=error)

    task.add_done_callback(_on_done)
    return task


async def shutdown_ingestion_tasks() -> None:
    tasks = [task for task in _ingest_tasks if not task.done()]
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


async def resume_unfinished_documents() -> int:
    """Requeue work interrupted by a restart. Returns the number of documents resumed."""
    async with async_session_factory() as session:
        result = await session.execute(
            select(Document.id).where(Document.status.in_(("queued", "processing")))
        )
        document_ids = list(result.scalars().all())
        if not document_ids:
            return 0
        await session.execute(
            update(Document)
            .where(Document.id.in_(document_ids))
            .values(status="queued", error_message=None, updated_at=utcnow())
        )
        await session.commit()
    for document_id in document_ids:
        schedule_ingestion(document_id)
    logger.info("Resumed %s unfinished document(s)", len(document_ids))
    return len(document_ids)


async def _mark_failed(document_id: UUID, message: str) -> None:
    try:
        async with async_session_factory() as session:
            await session.execute(
                update(Document)
                .where(Document.id == document_id)
                .values(
                    status="failed",
                    error_message=message[:500],
                    chunk_count=0,
                    updated_at=utcnow(),
                )
            )
            await session.commit()
    except Exception:
        logger.exception("Could not mark document %s as failed", document_id)


async def ingest_document(document_id: UUID) -> None:
    """Process one document. All failures are persisted on the document row."""
    settings = get_settings()
    async with async_session_factory() as session:
        document = await session.get(Document, document_id)
        if document is None or document.status not in {"queued", "processing"}:
            return
        stored_path = document.stored_path
        filename = document.filename
        kb_id = document.kb_id
        document.status = "processing"
        document.error_message = None
        document.chunk_count = 0
        document.updated_at = utcnow()
        await session.execute(delete(Chunk).where(Chunk.document_id == document_id))
        await session.commit()

    file_path = settings.data_dir / stored_path
    try:
        if not file_path.is_file():
            raise DocumentParseError("原始文件不存在，请重新上传")

        parsed = await asyncio.to_thread(parse_document, file_path, filename)
        drafts = await asyncio.to_thread(
            build_chunks,
            parsed.blocks,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )
        if not drafts:
            raise DocumentParseError("文档中没有可用于检索的文本内容")

        embedder = create_embedding_client(settings)
        embed_inputs = [
            embedding_input(parsed.title, draft.section, draft.content) for draft in drafts
        ]
        vectors = await embedder.embed(embed_inputs)
        if len(vectors) != len(drafts):
            raise EmbeddingError(f"向量数量与切片数量不一致（{len(vectors)} != {len(drafts)}）")
        for vector in vectors:
            if len(vector) != settings.embedding_dim:
                raise EmbeddingError(
                    f"向量维度不匹配：{len(vector)} != EMBEDDING_DIM={settings.embedding_dim}"
                )

        async with async_session_factory() as session, session.begin():
            document = await session.get(Document, document_id)
            if document is None:
                logger.info("Document %s disappeared during ingestion; skipping", document_id)
                return
            now = utcnow()
            session.add_all(
                [
                    Chunk(
                        document_id=document_id,
                        kb_id=kb_id,
                        chunk_index=draft.chunk_index,
                        content=draft.content,
                        token_count=draft.token_count,
                        page_start=draft.page_start,
                        page_end=draft.page_end,
                        section=draft.section,
                        meta=draft.meta,
                        embedding=vector,
                    )
                    for draft, vector in zip(drafts, vectors, strict=True)
                ]
            )
            document.title = parsed.title[:255]
            document.status = "ready"
            document.error_message = None
            document.page_count = parsed.page_count
            document.chunk_count = len(drafts)
            document.updated_at = now
        logger.info(
            "Ingested %s (%s chunks, dim=%s)", filename, len(drafts), settings.embedding_dim
        )
    except asyncio.CancelledError:
        raise
    except DocumentParseError as exc:
        await _mark_failed(document_id, str(exc))
    except EmbeddingError as exc:
        await _mark_failed(document_id, str(exc))
    except Exception:
        logger.exception("Unexpected ingestion failure for document %s", document_id)
        await _mark_failed(document_id, "文档处理失败，请稍后重试或重新上传")

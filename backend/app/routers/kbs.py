"""Knowledge base CRUD and vector-search preview endpoints."""

from __future__ import annotations

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_session
from app.models import Conversation, Document, KnowledgeBase, utcnow
from app.schemas import (
    KnowledgeBaseCreate,
    KnowledgeBaseOut,
    KnowledgeBaseUpdate,
    SearchHit,
    SearchRequest,
    SearchResponse,
)
from app.services.embeddings import EmbeddingError, create_embedding_client
from app.services.retrieval import RetrievalService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/kbs", tags=["knowledge-bases"])


async def knowledge_base_out(
    session: AsyncSession, knowledge_base: KnowledgeBase
) -> KnowledgeBaseOut:
    stats = (
        await session.execute(
            select(
                func.count(Document.id),
                func.count(Document.id).filter(Document.status == "ready"),
                func.coalesce(func.sum(Document.chunk_count).filter(Document.status == "ready"), 0),
            ).where(Document.kb_id == knowledge_base.id)
        )
    ).one()
    conversation_count = (
        await session.scalar(
            select(func.count(Conversation.id)).where(Conversation.kb_id == knowledge_base.id)
        )
        or 0
    )
    return KnowledgeBaseOut(
        id=knowledge_base.id,
        name=knowledge_base.name,
        description=knowledge_base.description,
        document_count=int(stats[0] or 0),
        ready_document_count=int(stats[1] or 0),
        chunk_count=int(stats[2] or 0),
        conversation_count=int(conversation_count),
        created_at=knowledge_base.created_at,
        updated_at=knowledge_base.updated_at,
    )


async def _get_kb_or_404(session: AsyncSession, kb_id: UUID) -> KnowledgeBase:
    knowledge_base = await session.get(KnowledgeBase, kb_id)
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="知识库不存在或已被删除")
    return knowledge_base


@router.get("", response_model=list[KnowledgeBaseOut])
async def list_knowledge_bases(
    session: AsyncSession = Depends(get_session),
) -> list[KnowledgeBaseOut]:
    knowledge_bases = (
        (await session.execute(select(KnowledgeBase).order_by(KnowledgeBase.created_at.asc())))
        .scalars()
        .all()
    )
    return [await knowledge_base_out(session, kb) for kb in knowledge_bases]


@router.post("", response_model=KnowledgeBaseOut, status_code=201)
async def create_knowledge_base(
    payload: KnowledgeBaseCreate,
    session: AsyncSession = Depends(get_session),
) -> KnowledgeBaseOut:
    existing = await session.scalar(
        select(KnowledgeBase.id).where(func.lower(KnowledgeBase.name) == payload.name.lower())
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="已存在同名知识库，请换一个名称")
    knowledge_base = KnowledgeBase(name=payload.name, description=payload.description)
    session.add(knowledge_base)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="已存在同名知识库，请换一个名称") from exc
    await session.refresh(knowledge_base)
    return await knowledge_base_out(session, knowledge_base)


@router.get("/{kb_id}", response_model=KnowledgeBaseOut)
async def get_knowledge_base(
    kb_id: UUID, session: AsyncSession = Depends(get_session)
) -> KnowledgeBaseOut:
    knowledge_base = await _get_kb_or_404(session, kb_id)
    return await knowledge_base_out(session, knowledge_base)


@router.patch("/{kb_id}", response_model=KnowledgeBaseOut)
async def update_knowledge_base(
    kb_id: UUID,
    payload: KnowledgeBaseUpdate,
    session: AsyncSession = Depends(get_session),
) -> KnowledgeBaseOut:
    knowledge_base = await _get_kb_or_404(session, kb_id)
    if payload.name is not None:
        duplicate = await session.scalar(
            select(KnowledgeBase.id).where(
                func.lower(KnowledgeBase.name) == payload.name.lower(),
                KnowledgeBase.id != kb_id,
            )
        )
        if duplicate is not None:
            raise HTTPException(status_code=409, detail="已存在同名知识库，请换一个名称")
        knowledge_base.name = payload.name
    if payload.description is not None:
        knowledge_base.description = payload.description
    knowledge_base.updated_at = utcnow()
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="已存在同名知识库，请换一个名称") from exc
    await session.refresh(knowledge_base)
    return await knowledge_base_out(session, knowledge_base)


@router.delete("/{kb_id}", status_code=204)
async def delete_knowledge_base(
    kb_id: UUID, session: AsyncSession = Depends(get_session)
) -> Response:
    knowledge_base = await _get_kb_or_404(session, kb_id)
    total = await session.scalar(select(func.count(KnowledgeBase.id))) or 0
    if total <= 1:
        raise HTTPException(status_code=409, detail="至少需要保留一个知识库")
    stored_paths = (
        (await session.execute(select(Document.stored_path).where(Document.kb_id == kb_id)))
        .scalars()
        .all()
    )
    await session.delete(knowledge_base)
    await session.commit()

    settings = get_settings()
    for stored_path in stored_paths:
        try:
            (settings.data_dir / stored_path).unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not remove stored file %s", stored_path, exc_info=True)
    return Response(status_code=204)


@router.post("/{kb_id}/search", response_model=SearchResponse)
async def search_knowledge_base(
    kb_id: UUID,
    payload: SearchRequest,
    session: AsyncSession = Depends(get_session),
) -> SearchResponse:
    """Debug/preview endpoint for the single pgvector retrieval route (no LLM)."""
    await _get_kb_or_404(session, kb_id)
    settings = get_settings()
    service = RetrievalService(session, create_embedding_client(settings), settings)
    try:
        results = await service.search(
            kb_id, payload.query, top_k=payload.top_k or settings.rag_top_k
        )
    except EmbeddingError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return SearchResponse(
        query=payload.query,
        hits=[
            SearchHit(
                chunk_id=result.chunk_id,
                document_id=result.document_id,
                document_title=result.document_title,
                locator=result.locator,
                section=result.section,
                page_start=result.page_start,
                page_end=result.page_end,
                content=result.content,
                score=round(result.score, 4),
            )
            for result in results
        ],
    )

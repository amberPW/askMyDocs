"""Document upload, listing, retry/reindex, and deletion endpoints."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_session
from app.models import Document, KnowledgeBase, utcnow
from app.schemas import DocumentOut
from app.services.document_parser import (
    ALLOWED_EXTENSIONS,
    ALLOWED_EXTENSIONS_LABEL,
    infer_mime_type,
    safe_filename,
    title_from_filename,
)
from app.services.ingestion import schedule_ingestion

logger = logging.getLogger(__name__)
router = APIRouter(tags=["documents"])


async def _get_kb_or_404(session: AsyncSession, kb_id: UUID) -> KnowledgeBase:
    knowledge_base = await session.get(KnowledgeBase, kb_id)
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="知识库不存在或已被删除")
    return knowledge_base


async def _get_document_or_404(session: AsyncSession, document_id: UUID) -> Document:
    document = await session.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="文档不存在或已被删除")
    return document


@router.get("/kbs/{kb_id}/documents", response_model=list[DocumentOut])
async def list_documents(
    kb_id: UUID, session: AsyncSession = Depends(get_session)
) -> list[DocumentOut]:
    await _get_kb_or_404(session, kb_id)
    documents = (
        (
            await session.execute(
                select(Document).where(Document.kb_id == kb_id).order_by(Document.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [DocumentOut.model_validate(document) for document in documents]


@router.post("/kbs/{kb_id}/documents", response_model=DocumentOut, status_code=202)
async def upload_document(
    kb_id: UUID,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
) -> DocumentOut:
    settings = get_settings()
    await _get_kb_or_404(session, kb_id)

    filename = safe_filename(file.filename)
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail=f"暂不支持该文件格式，请上传 {ALLOWED_EXTENSIONS_LABEL} 文件",
        )

    data_parts: list[bytes] = []
    total = 0
    try:
        while True:
            part = await file.read(1024 * 1024)
            if not part:
                break
            total += len(part)
            if total > settings.max_upload_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"单个文件不能超过 {settings.max_upload_mb} MB",
                )
            data_parts.append(part)
    finally:
        await file.close()

    data = b"".join(data_parts)
    if not data:
        raise HTTPException(status_code=400, detail="不能上传空文件")

    sha256 = hashlib.sha256(data).hexdigest()
    duplicate = await session.scalar(
        select(Document).where(Document.kb_id == kb_id, Document.sha256 == sha256)
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=409,
            detail=f"知识库中已存在相同内容的文档《{duplicate.title}》",
        )

    stored_relative = f"uploads/{uuid4().hex}{extension}"
    stored_path = settings.data_dir / stored_relative
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(stored_path.write_bytes, data)

    document = Document(
        kb_id=kb_id,
        filename=filename,
        title=title_from_filename(filename),
        mime_type=infer_mime_type(filename),
        size_bytes=len(data),
        sha256=sha256,
        stored_path=stored_relative,
        status="queued",
        error_message=None,
        page_count=None,
        chunk_count=0,
    )
    session.add(document)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        await asyncio.to_thread(stored_path.unlink, True)
        raise HTTPException(status_code=409, detail="该文档已存在，请勿重复上传") from exc
    await session.refresh(document)
    result = DocumentOut.model_validate(document)
    schedule_ingestion(document.id)
    return result


@router.post("/documents/{document_id}/reindex", response_model=DocumentOut, status_code=202)
async def reindex_document(
    document_id: UUID, session: AsyncSession = Depends(get_session)
) -> DocumentOut:
    document = await _get_document_or_404(session, document_id)
    if document.status in {"queued", "processing"}:
        raise HTTPException(status_code=409, detail="文档正在处理中，请稍候")
    settings = get_settings()
    if not (settings.data_dir / document.stored_path).is_file():
        raise HTTPException(status_code=409, detail="原始文件不存在，请删除后重新上传")

    document.status = "queued"
    document.error_message = None
    document.chunk_count = 0
    document.updated_at = utcnow()
    await session.commit()
    await session.refresh(document)
    result = DocumentOut.model_validate(document)
    schedule_ingestion(document.id)
    return result


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(
    document_id: UUID, session: AsyncSession = Depends(get_session)
) -> Response:
    document = await _get_document_or_404(session, document_id)
    if document.status in {"queued", "processing"}:
        raise HTTPException(status_code=409, detail="文档正在处理中，请稍后再删除")
    stored_path = document.stored_path
    await session.delete(document)
    await session.commit()
    settings = get_settings()
    try:
        (settings.data_dir / stored_path).unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not remove stored file %s", stored_path, exc_info=True)
    return Response(status_code=204)

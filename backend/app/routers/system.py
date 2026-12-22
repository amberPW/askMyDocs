"""Read-only runtime status and health endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from app import __version__
from app.config import get_settings
from app.database import engine
from app.schemas import HealthOut, SystemStatus
from app.services.document_parser import ALLOWED_EXTENSIONS

router = APIRouter(tags=["system"])


@router.get("/status", response_model=SystemStatus)
async def get_runtime_status() -> SystemStatus:
    settings = get_settings()
    return SystemStatus(
        app_name=settings.app_name,
        version=__version__,
        demo_mode=settings.is_demo,
        llm_provider=settings.llm_provider,
        llm_model=("mock-extractive" if settings.llm_provider == "mock" else settings.llm_model),
        embedding_provider=settings.embedding_provider,
        embedding_model=(
            "hash-embedding-v1"
            if settings.embedding_provider == "hash"
            else settings.embedding_model
        ),
        embedding_dim=settings.embedding_dim,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        retrieval_top_k=settings.rag_top_k,
        agent_max_steps=settings.agent_max_steps,
        allowed_extensions=list(ALLOWED_EXTENSIONS.keys()),
        max_upload_mb=settings.max_upload_mb,
        max_message_chars=settings.max_message_chars,
    )


@router.get("/health", response_model=HealthOut)
async def health_check() -> HealthOut:
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
            vector_version = await connection.scalar(
                text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            )
    except Exception as exc:
        raise HTTPException(status_code=503, detail="数据库不可用") from exc
    if vector_version is None:
        raise HTTPException(status_code=503, detail="pgvector 扩展尚未安装")
    return HealthOut(status="ok", database="ok", pgvector=True)

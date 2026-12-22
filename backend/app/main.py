"""AskMyDocs FastAPI application entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app import __version__
from app.config import get_settings
from app.database import async_session_factory, engine
from app.db.migrations import (
    SchemaDimensionMismatch,
    run_migrations,
    wait_for_database,
)
from app.models import KnowledgeBase, Message, utcnow
from app.routers import conversations, documents, kbs, runs, system
from app.services.ingestion import resume_unfinished_documents, shutdown_ingestion_tasks

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


async def ensure_default_knowledge_base() -> None:
    async with async_session_factory() as session:
        count = await session.scalar(select(func.count(KnowledgeBase.id))) or 0
        if count > 0:
            return
        session.add(
            KnowledgeBase(
                name="我的知识库",
                description="上传文档，开始有据可查的问答",
            )
        )
        try:
            await session.commit()
            logger.info("Created the default knowledge base")
        except IntegrityError:
            await session.rollback()


async def mark_interrupted_streams() -> int:
    """A process restart cannot resume an in-flight model stream; mark it failed."""
    async with async_session_factory() as session:
        result = await session.execute(
            update(Message)
            .where(Message.role == "assistant", Message.status == "streaming")
            .values(status="failed", updated_at=utcnow())
        )
        await session.commit()
        return int(result.rowcount or 0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    del app
    runtime_settings = get_settings()
    runtime_settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    await wait_for_database(engine, attempts=30, delay_seconds=1.0)
    try:
        await run_migrations(engine, runtime_settings)
    except SchemaDimensionMismatch as exc:
        logger.error("%s", exc)
        raise
    await ensure_default_knowledge_base()
    interrupted = await mark_interrupted_streams()
    if interrupted:
        logger.warning("Marked %s interrupted assistant message(s) as failed", interrupted)
    await resume_unfinished_documents()
    logger.info(
        "AskMyDocs %s ready | llm=%s | embeddings=%s (%s-dim) | demo=%s",
        __version__,
        runtime_settings.llm_provider,
        runtime_settings.embedding_provider,
        runtime_settings.embedding_dim,
        runtime_settings.is_demo,
    )
    try:
        yield
    finally:
        await shutdown_ingestion_tasks()
        await engine.dispose()


app = FastAPI(
    title="AskMyDocs API",
    version=__version__,
    description=(
        "Citation-first RAG over your documents: pgvector single-route retrieval, "
        "a hand-written streaming tool-calling agent loop, and SSE output."
    ),
    lifespan=lifespan,
    docs_url=f"{settings.api_prefix}/docs",
    redoc_url=None,
    openapi_url=f"{settings.api_prefix}/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    del request
    parts: list[str] = []
    for error in exc.errors()[:3]:
        location = ".".join(str(item) for item in error.get("loc", ()) if item != "body")
        message = str(error.get("msg", "参数不合法"))
        parts.append(f"{location}: {message}" if location else message)
    return JSONResponse(
        status_code=422,
        content={"detail": "请求参数不合法" + ("：" + "；".join(parts) if parts else "")},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "服务器内部错误，请稍后重试"})


app.include_router(system.router, prefix=settings.api_prefix)
app.include_router(kbs.router, prefix=settings.api_prefix)
app.include_router(documents.router, prefix=settings.api_prefix)
app.include_router(conversations.router, prefix=settings.api_prefix)
app.include_router(runs.router, prefix=settings.api_prefix)


@app.get(settings.api_prefix, include_in_schema=False)
async def api_root() -> dict[str, Any]:
    return {
        "name": settings.app_name,
        "version": __version__,
        "docs": f"{settings.api_prefix}/docs",
        "health": f"{settings.api_prefix}/health",
    }

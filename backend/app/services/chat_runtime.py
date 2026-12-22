"""SSE encoding and lifecycle management for one streaming agent run."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Sequence
from typing import Any
from uuid import UUID

import anyio
from sqlalchemy import update

from app.config import Settings
from app.database import async_session_factory
from app.models import Conversation, Message, utcnow
from app.services.agent import (
    AgentEvent,
    RunAccumulator,
    RunCancelled,
    RunControl,
    run_agent,
)
from app.services.embeddings import (
    EmbeddingError,
    create_embedding_client,
)
from app.services.llm import LLMError, create_llm_client
from app.services.retrieval import RetrievalService, SearchResult

logger = logging.getLogger(__name__)

# In-process registry used by the cancel endpoint. The deployment runs a single
# uvicorn worker; a multi-worker deployment would move this to Redis.
RUNS: dict[str, RunControl] = {}

SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def sse_encode(event_type: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str)
    return f"event: {event_type}\ndata: {payload}\n\n"


async def _persist_assistant_message(
    *,
    assistant_message_id: UUID,
    conversation_id: UUID,
    accumulator: RunAccumulator,
    status: str,
) -> None:
    citations = accumulator.used_citations()
    async with async_session_factory() as session:
        message = await session.get(Message, assistant_message_id)
        if message is None:
            return
        now = utcnow()
        message.content = accumulator.content()
        message.citations = citations
        message.trace = accumulator.trace
        message.usage = accumulator.usage
        message.status = status
        message.updated_at = now
        await session.execute(
            update(Conversation).where(Conversation.id == conversation_id).values(updated_at=now)
        )
        await session.commit()


def _event_payload(event: AgentEvent) -> dict[str, Any]:
    return event.data


async def stream_agent_response(
    *,
    run_id: str,
    conversation_id: UUID,
    kb_id: UUID,
    kb_name: str,
    user_message_id: UUID,
    assistant_message_id: UUID,
    history: Sequence[dict[str, str]],
    settings: Settings,
    control: RunControl,
    accumulator: RunAccumulator,
) -> AsyncIterator[str]:
    """Bridge the hand-written agent loop to SSE and persist the final message."""
    finalized = False

    async def search_fn(query: str, top_k: int) -> list[SearchResult]:
        async with async_session_factory() as search_session:
            service = RetrievalService(search_session, create_embedding_client(settings), settings)
            return await service.search(kb_id, query, top_k=top_k)

    try:
        yield sse_encode(
            "run.started",
            {
                "run_id": run_id,
                "conversation_id": str(conversation_id),
                "user_message_id": str(user_message_id),
                "assistant_message_id": str(assistant_message_id),
            },
        )
        llm = create_llm_client(settings)
        async for event in run_agent(
            llm=llm,
            search_fn=search_fn,
            history=history,
            kb_name=kb_name,
            settings=settings,
            control=control,
            accumulator=accumulator,
        ):
            yield sse_encode(event.type, _event_payload(event))

        citations = accumulator.used_citations()
        yield sse_encode("citations", {"citations": citations})
        await _persist_assistant_message(
            assistant_message_id=assistant_message_id,
            conversation_id=conversation_id,
            accumulator=accumulator,
            status="completed",
        )
        finalized = True
        yield sse_encode(
            "run.completed",
            {
                "run_id": run_id,
                "conversation_id": str(conversation_id),
                "message_id": str(assistant_message_id),
                "status": "completed",
                "usage": accumulator.usage,
                "citation_count": len(citations),
            },
        )
    except RunCancelled:
        citations = accumulator.used_citations()
        yield sse_encode("citations", {"citations": citations})
        await _persist_assistant_message(
            assistant_message_id=assistant_message_id,
            conversation_id=conversation_id,
            accumulator=accumulator,
            status="stopped",
        )
        finalized = True
        yield sse_encode(
            "run.stopped",
            {
                "run_id": run_id,
                "conversation_id": str(conversation_id),
                "message_id": str(assistant_message_id),
                "status": "stopped",
            },
        )
    except asyncio.CancelledError:
        # The browser aborted the fetch or the server is shutting down. Keep the
        # partial text and mark it as stopped so a page refresh shows the truth.
        try:
            # Starlette streams inside an anyio cancel scope. Shield the database
            # cleanup so a disconnect cannot leave the assistant row "streaming".
            with anyio.CancelScope(shield=True):
                await _persist_assistant_message(
                    assistant_message_id=assistant_message_id,
                    conversation_id=conversation_id,
                    accumulator=accumulator,
                    status="stopped",
                )
                finalized = True
        except Exception:
            logger.exception("Failed to persist cancelled assistant message")
        raise
    except GeneratorExit:
        # Some ASGI servers close the response generator instead of cancelling it.
        try:
            with anyio.CancelScope(shield=True):
                await _persist_assistant_message(
                    assistant_message_id=assistant_message_id,
                    conversation_id=conversation_id,
                    accumulator=accumulator,
                    status="stopped",
                )
                finalized = True
        except Exception:
            logger.exception("Failed to persist closed assistant message")
        raise
    except (LLMError, EmbeddingError) as exc:
        error_message = str(exc)[:300] or "生成回答时发生错误，请稍后重试"
        await _persist_assistant_message(
            assistant_message_id=assistant_message_id,
            conversation_id=conversation_id,
            accumulator=accumulator,
            status="failed",
        )
        finalized = True
        yield sse_encode("run.error", {"code": "generation_failed", "message": error_message})
    except Exception:
        logger.exception("Unexpected failure during streaming generation")
        try:
            await _persist_assistant_message(
                assistant_message_id=assistant_message_id,
                conversation_id=conversation_id,
                accumulator=accumulator,
                status="failed",
            )
        except Exception:
            logger.exception("Failed to persist failed assistant message")
        finalized = True
        yield sse_encode(
            "run.error",
            {"code": "internal_error", "message": "生成回答时发生内部错误，请稍后重试"},
        )
    finally:
        RUNS.pop(run_id, None)
        if not finalized:
            logger.info("Stream for run %s ended without finalization", run_id)

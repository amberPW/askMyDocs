"""Conversation CRUD and the SSE streaming chat endpoint."""

from __future__ import annotations

import logging
import re
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_session
from app.models import Conversation, KnowledgeBase, Message, utcnow
from app.schemas import (
    ConversationCreate,
    ConversationOut,
    ConversationUpdate,
    MessageCreate,
    MessageOut,
)
from app.services.agent import RunAccumulator, RunControl
from app.services.chat_runtime import (
    RUNS,
    SSE_HEADERS,
    stream_agent_response,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["conversations"])

_CITATION_MARKER_RE = re.compile(r"\[\d{1,3}\]")
_MARKDOWN_PREFIX_RE = re.compile(r"^[#>*\-\s]+")


def derive_title(content: str) -> str:
    first_line = next((line.strip() for line in content.splitlines() if line.strip()), "")
    title = _MARKDOWN_PREFIX_RE.sub("", first_line)
    title = re.sub(r"\s+", " ", title).strip()
    if not title:
        title = "新对话"
    if len(title) > 30:
        title = title[:30].rstrip() + "…"
    return title[:120]


async def _get_conversation_or_404(session: AsyncSession, conversation_id: UUID) -> Conversation:
    conversation = await session.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在或已被删除")
    return conversation


@router.get("/kbs/{kb_id}/conversations", response_model=list[ConversationOut])
async def list_conversations(
    kb_id: UUID, session: AsyncSession = Depends(get_session)
) -> list[ConversationOut]:
    if await session.get(KnowledgeBase, kb_id) is None:
        raise HTTPException(status_code=404, detail="知识库不存在或已被删除")
    rows = (
        await session.execute(
            select(Conversation, func.count(Message.id).label("message_count"))
            .outerjoin(Message, Message.conversation_id == Conversation.id)
            .where(Conversation.kb_id == kb_id)
            .group_by(Conversation.id)
            .order_by(Conversation.updated_at.desc())
        )
    ).all()
    return [
        ConversationOut(
            id=conversation.id,
            kb_id=conversation.kb_id,
            title=conversation.title,
            message_count=int(message_count or 0),
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
        )
        for conversation, message_count in rows
    ]


@router.post("/kbs/{kb_id}/conversations", response_model=ConversationOut, status_code=201)
async def create_conversation(
    kb_id: UUID,
    payload: ConversationCreate | None = None,
    session: AsyncSession = Depends(get_session),
) -> ConversationOut:
    if await session.get(KnowledgeBase, kb_id) is None:
        raise HTTPException(status_code=404, detail="知识库不存在或已被删除")
    conversation = Conversation(
        kb_id=kb_id, title=(payload.title if payload and payload.title else "新对话")[:120]
    )
    session.add(conversation)
    await session.commit()
    await session.refresh(conversation)
    return ConversationOut(
        id=conversation.id,
        kb_id=conversation.kb_id,
        title=conversation.title,
        message_count=0,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


@router.patch("/conversations/{conversation_id}", response_model=ConversationOut)
async def rename_conversation(
    conversation_id: UUID,
    payload: ConversationUpdate,
    session: AsyncSession = Depends(get_session),
) -> ConversationOut:
    conversation = await _get_conversation_or_404(session, conversation_id)
    conversation.title = payload.title
    conversation.updated_at = utcnow()
    await session.commit()
    await session.refresh(conversation)
    message_count = (
        await session.scalar(
            select(func.count(Message.id)).where(Message.conversation_id == conversation_id)
        )
        or 0
    )
    return ConversationOut(
        id=conversation.id,
        kb_id=conversation.kb_id,
        title=conversation.title,
        message_count=int(message_count),
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: UUID, session: AsyncSession = Depends(get_session)
) -> Response:
    conversation = await _get_conversation_or_404(session, conversation_id)
    await session.delete(conversation)
    await session.commit()
    return Response(status_code=204)


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
async def list_messages(
    conversation_id: UUID, session: AsyncSession = Depends(get_session)
) -> list[MessageOut]:
    await _get_conversation_or_404(session, conversation_id)
    messages = (
        (
            await session.execute(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.asc(), Message.id.asc())
            )
        )
        .scalars()
        .all()
    )
    return [MessageOut.model_validate(message) for message in messages]


@router.post("/conversations/{conversation_id}/messages")
async def create_message(
    conversation_id: UUID,
    payload: MessageCreate,
    session: AsyncSession = Depends(get_session),
) -> StreamingResponse:
    settings = get_settings()
    content = payload.content.strip()
    if not content:
        raise HTTPException(status_code=400, detail="问题不能为空")
    if len(content) > settings.max_message_chars:
        raise HTTPException(
            status_code=400, detail=f"单条问题不能超过 {settings.max_message_chars} 个字符"
        )

    conversation = await _get_conversation_or_404(session, conversation_id)
    knowledge_base = await session.get(KnowledgeBase, conversation.kb_id)
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="知识库不存在或已被删除")

    active_message = await session.scalar(
        select(Message.id)
        .where(
            Message.conversation_id == conversation_id,
            Message.role == "assistant",
            Message.status == "streaming",
        )
        .limit(1)
    )
    if active_message is not None:
        raise HTTPException(status_code=409, detail="上一条回答仍在生成中，请稍候")

    prior_messages = (
        (
            await session.execute(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.desc(), Message.id.desc())
                .limit(settings.chat_history_limit)
            )
        )
        .scalars()
        .all()
    )
    history: list[dict[str, str]] = []
    for message in reversed(prior_messages):
        if message.role == "assistant":
            if message.status != "completed" or not message.content.strip():
                continue
            clean = _CITATION_MARKER_RE.sub("", message.content).strip()
            if clean:
                history.append({"role": "assistant", "content": clean[:4000]})
        elif message.role == "user" and message.content.strip():
            history.append({"role": "user", "content": message.content.strip()[:4000]})
    history.append({"role": "user", "content": content})

    now = utcnow()
    user_message = Message(
        id=uuid4(),
        conversation_id=conversation_id,
        role="user",
        content=content,
        status="completed",
        created_at=now,
        updated_at=now,
    )
    assistant_message = Message(
        id=uuid4(),
        conversation_id=conversation_id,
        role="assistant",
        content="",
        status="streaming",
        citations=[],
        trace=[],
        usage={},
        created_at=now + timedelta(microseconds=1),
        updated_at=now + timedelta(microseconds=1),
    )
    session.add_all([user_message, assistant_message])
    conversation.updated_at = assistant_message.created_at
    if conversation.title in {"", "新对话"}:
        conversation.title = derive_title(content)
    await session.commit()

    run_id = uuid4().hex
    control = RunControl(run_id=run_id)
    RUNS[run_id] = control
    accumulator = RunAccumulator(run_id=run_id)

    async def event_stream():
        async for frame in stream_agent_response(
            run_id=run_id,
            conversation_id=conversation_id,
            kb_id=knowledge_base.id,
            kb_name=knowledge_base.name,
            user_message_id=user_message.id,
            assistant_message_id=assistant_message.id,
            history=history,
            settings=settings,
            control=control,
            accumulator=accumulator,
        ):
            yield frame

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )

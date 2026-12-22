"""Pydantic request/response schemas shared by the API layer."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=300)

    @field_validator("name", "description", mode="before")
    @classmethod
    def strip_text(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class KnowledgeBaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=300)

    @field_validator("name", "description", mode="before")
    @classmethod
    def strip_text(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class KnowledgeBaseOut(BaseModel):
    id: UUID
    name: str
    description: str
    document_count: int = 0
    ready_document_count: int = 0
    chunk_count: int = 0
    conversation_count: int = 0
    created_at: datetime
    updated_at: datetime


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kb_id: UUID
    filename: str
    title: str
    mime_type: str
    size_bytes: int
    status: str
    error_message: str | None = None
    page_count: int | None = None
    chunk_count: int
    created_at: datetime
    updated_at: datetime


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=120)

    @field_validator("title", mode="before")
    @classmethod
    def normalize_title(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class ConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=120)

    @field_validator("title", mode="before")
    @classmethod
    def strip_title(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class ConversationOut(BaseModel):
    id: UUID
    kb_id: UUID
    title: str
    message_count: int = 0
    created_at: datetime
    updated_at: datetime


class CitationOut(BaseModel):
    citation_no: int
    chunk_id: UUID
    document_id: UUID
    document_title: str
    locator: str
    section: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    quote: str
    score: float


class TraceStepOut(BaseModel):
    step: int
    tool: str
    query: str
    top_k: int
    result_count: int
    citation_nos: list[int] = Field(default_factory=list)
    duration_ms: int = 0
    error: str | None = None


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    role: str
    content: str
    status: str
    citations: list[CitationOut] = Field(default_factory=list)
    trace: list[TraceStepOut] = Field(default_factory=list)
    usage: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=20000)

    @field_validator("content", mode="before")
    @classmethod
    def strip_content(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    top_k: int | None = Field(default=None, ge=1, le=20)

    @field_validator("query", mode="before")
    @classmethod
    def strip_query(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class SearchHit(BaseModel):
    chunk_id: UUID
    document_id: UUID
    document_title: str
    locator: str
    section: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    content: str
    score: float


class SearchResponse(BaseModel):
    query: str
    hits: list[SearchHit]


class RunCancelOut(BaseModel):
    cancelled: bool


class SystemStatus(BaseModel):
    app_name: str
    version: str
    demo_mode: bool
    llm_provider: str
    llm_model: str
    embedding_provider: str
    embedding_model: str
    embedding_dim: int
    chunk_size: int
    chunk_overlap: int
    retrieval_strategy: str = "pgvector-cosine-single-route"
    retrieval_top_k: int
    agent_max_steps: int
    allowed_extensions: list[str]
    max_upload_mb: int
    max_message_chars: int


class HealthOut(BaseModel):
    status: str
    database: str
    pgvector: bool

"""Application settings loaded from environment variables and .env files."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "AskMyDocs"
    app_env: Literal["development", "test", "production"] = "development"
    app_version: str = "1.0.0"
    api_prefix: str = "/api"
    log_level: str = "INFO"

    # Persistence
    database_url: str = "postgresql+asyncpg://askmydocs:askmydocs@localhost:5432/askmydocs"
    data_dir: Path = Path("./data")
    sql_echo: bool = False

    # HTTP
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    max_upload_mb: int = Field(default=20, ge=1, le=100)
    max_message_chars: int = Field(default=4000, ge=100, le=20000)

    # Chunking (measured in characters; token_count is an approximation for display)
    chunk_size: int = Field(default=800, ge=200, le=4000)
    chunk_overlap: int = Field(default=120, ge=0, le=1000)

    # Embeddings
    embedding_provider: Literal["openai", "hash"] = "hash"
    embedding_base_url: str = "https://api.siliconflow.cn/v1"
    embedding_api_key: str = ""
    embedding_model: str = "BAAI/bge-m3"
    embedding_dim: int = Field(default=1024, ge=16, le=2000)
    embedding_batch_size: int = Field(default=32, ge=1, le=256)
    embedding_timeout_seconds: float = Field(default=60.0, ge=5, le=300)
    embedding_max_retries: int = Field(default=2, ge=0, le=5)

    # Chat model (OpenAI-compatible) or the built-in offline mock
    llm_provider: Literal["openai", "mock"] = "mock"
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"
    llm_timeout_seconds: float = Field(default=90.0, ge=5, le=600)
    llm_temperature: float = Field(default=0.1, ge=0, le=2)
    llm_max_tokens: int = Field(default=1800, ge=128, le=16000)
    mock_stream_delay: float = Field(default=0.018, ge=0, le=1)

    # Agent + single-route vector retrieval
    agent_max_steps: int = Field(default=4, ge=1, le=8)
    rag_top_k: int = Field(default=5, ge=1, le=8)
    rag_tool_max_top_k: int = Field(default=8, ge=1, le=20)
    rag_min_score: float = Field(default=0.18, ge=-1, le=1)
    rag_max_context_chars: int = Field(default=1400, ge=200, le=8000)
    chat_history_limit: int = Field(default=12, ge=2, le=50)

    @model_validator(mode="after")
    def validate_chunking(self) -> Settings:
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP 必须小于 CHUNK_SIZE")
        if self.rag_tool_max_top_k < self.rag_top_k:
            raise ValueError("RAG_TOOL_MAX_TOP_K 不能小于 RAG_TOP_K")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def is_demo(self) -> bool:
        return self.llm_provider == "mock" or self.embedding_provider == "hash"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from typing import Any

import pytest

_TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
_TEST_DATA_DIR: str | None = None

if _TEST_DATABASE_URL:
    # Configure the app before any ``app.*`` module is imported. Module-level
    # engines and pgvector column types read these settings at import time.
    os.environ["DATABASE_URL"] = _TEST_DATABASE_URL
    os.environ.setdefault("EMBEDDING_DIM", "64")
    os.environ.setdefault("EMBEDDING_PROVIDER", "hash")
    os.environ.setdefault("LLM_PROVIDER", "mock")
    os.environ.setdefault("MOCK_STREAM_DELAY", "0")
    os.environ.setdefault("RAG_MIN_SCORE", "0.0")
    os.environ.setdefault("RAG_TOP_K", "3")
    _TEST_DATA_DIR = tempfile.mkdtemp(prefix="askmydocs-test-")
    os.environ["DATA_DIR"] = _TEST_DATA_DIR
    atexit.register(shutil.rmtree, _TEST_DATA_DIR, True)


@pytest.fixture
def make_settings():
    from app.config import Settings

    def factory(**overrides: Any) -> Settings:
        values: dict[str, Any] = {
            "llm_provider": "mock",
            "embedding_provider": "hash",
            "embedding_dim": 64,
            "mock_stream_delay": 0.0,
            "rag_min_score": -1.0,
            "rag_top_k": 3,
            "agent_max_steps": 3,
            "chunk_size": 200,
            "chunk_overlap": 20,
        }
        values.update(overrides)
        return Settings(_env_file=None, **values)

    return factory

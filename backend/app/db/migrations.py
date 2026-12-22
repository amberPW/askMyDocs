"""A tiny, dependency-free SQL migration runner.

Each ``*.sql`` file in ``app/db/migrations`` is applied once, in filename order,
inside a transaction protected by a PostgreSQL advisory lock. SQL files can use
the ``{{EMBEDDING_DIM}}`` placeholder, which is replaced with the configured
embedding dimension.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
MIGRATION_LOCK_KEY = 731_942_061


class SchemaDimensionMismatch(RuntimeError):
    """Raised when EMBEDDING_DIM no longer matches the persisted vector column."""


def split_sql_statements(sql: str) -> list[str]:
    """Split a migration file into statements asyncpg can execute individually.

    Handles line comments, block comments, single/double quoted strings and
    doubled quotes. Migrations in this project are plain DDL; dollar-quoted
    function bodies are intentionally not supported by this small splitter.
    """
    statements: list[str] = []
    buffer: list[str] = []
    index = 0
    length = len(sql)
    in_single = False
    in_double = False
    in_line_comment = False
    in_block_comment = False

    while index < length:
        char = sql[index]
        nxt = sql[index + 1] if index + 1 < length else ""
        if in_line_comment:
            if char == "\n":
                in_line_comment = False
                buffer.append(char)
            index += 1
            continue
        if in_block_comment:
            if char == "*" and nxt == "/":
                in_block_comment = False
                buffer.append("*/")
                index += 2
                continue
            index += 1
            continue
        if in_single:
            buffer.append(char)
            if char == "'":
                if nxt == "'":
                    buffer.append(nxt)
                    index += 2
                    continue
                in_single = False
            index += 1
            continue
        if in_double:
            buffer.append(char)
            if char == '"':
                if nxt == '"':
                    buffer.append(nxt)
                    index += 2
                    continue
                in_double = False
            index += 1
            continue

        if char == "-" and nxt == "-":
            in_line_comment = True
            index += 2
            continue
        if char == "/" and nxt == "*":
            in_block_comment = True
            index += 2
            continue
        if char == "'":
            in_single = True
            buffer.append(char)
            index += 1
            continue
        if char == '"':
            in_double = True
            buffer.append(char)
            index += 1
            continue
        if char == ";":
            statement = "".join(buffer).strip()
            if statement:
                statements.append(statement)
            buffer.clear()
            index += 1
            continue
        buffer.append(char)
        index += 1

    remainder = "".join(buffer).strip()
    if remainder:
        statements.append(remainder)
    return statements


async def wait_for_database(
    engine: AsyncEngine, *, attempts: int = 30, delay_seconds: float = 1.0
) -> None:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            return
        except (OSError, SQLAlchemyError) as exc:
            last_error = exc
            if attempt == attempts:
                break
            logger.warning("Database is not ready (attempt %s/%s): %s", attempt, attempts, exc)
            await asyncio.sleep(delay_seconds)
    raise RuntimeError(
        "无法连接 PostgreSQL，请确认数据库已启动且 DATABASE_URL 配置正确。"
    ) from last_error


async def run_migrations(engine: AsyncEngine, settings: Settings | None = None) -> list[str]:
    """Apply pending migrations and return the versions applied in this call."""
    settings = settings or get_settings()
    applied_now: list[str] = []
    migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not migration_files:
        raise RuntimeError("未找到数据库迁移文件")

    async with engine.begin() as connection:
        await connection.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK_KEY}
        )
        await connection.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version VARCHAR(120) PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
        )
        result = await connection.execute(text("SELECT version FROM schema_migrations"))
        applied = {row[0] for row in result}

        for path in migration_files:
            version = path.name
            if version in applied:
                continue
            sql = path.read_text(encoding="utf-8").replace(
                "{{EMBEDDING_DIM}}", str(settings.embedding_dim)
            )
            try:
                statements = split_sql_statements(sql)
                for statement in statements:
                    await connection.exec_driver_sql(statement)
                await connection.execute(
                    text("INSERT INTO schema_migrations (version) VALUES (:version)"),
                    {"version": version},
                )
            except Exception as exc:
                raise RuntimeError(f"数据库迁移 {version} 执行失败：{exc}") from exc
            applied_now.append(version)
            logger.info("Applied database migration %s", version)

    await validate_embedding_dimension(engine, settings.embedding_dim)
    return applied_now


async def validate_embedding_dimension(engine: AsyncEngine, expected_dim: int) -> None:
    async with engine.connect() as connection:
        result = await connection.execute(
            text(
                """
                SELECT format_type(a.atttypid, a.atttypmod)
                FROM pg_attribute a
                JOIN pg_class c ON c.oid = a.attrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE c.relname = 'chunks'
                  AND a.attname = 'embedding'
                  AND a.attnum > 0
                  AND NOT a.attisdropped
                  AND n.nspname = current_schema()
                """
            )
        )
        column_type = result.scalar_one_or_none()

    expected = f"vector({expected_dim})"
    if column_type != expected:
        raise SchemaDimensionMismatch(
            f"向量列维度为 {column_type}，但 EMBEDDING_DIM={expected_dim}。"
            "切换向量模型或维度后，请重建数据库（例如 docker compose down -v）再启动。"
        )

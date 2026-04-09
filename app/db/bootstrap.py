import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.db.base import Base

log = logging.getLogger(__name__)


async def ensure_sqlite_schema(engine: AsyncEngine) -> None:
    """Create tables when using SQLite (no Alembic required)."""
    import app.models  # noqa: F401 - register metadata

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    log.info("sqlite_schema_ready")


async def verify_db_connectivity(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    log.info("database_connectivity_ok")


async def verify_redis_connectivity(redis: Any) -> None:
    """Ping Redis. Raises RuntimeError if unavailable (production / local-prod path)."""
    try:
        await redis.ping()
    except Exception as exc:
        log.exception("redis_connectivity_failed")
        raise RuntimeError(
            "Redis недоступен: проверьте REDIS_URL, пароль и что сервер Redis запущен "
            "(для быстрого режима без Redis используйте LOCAL_DEV=true и fakeredis)."
        ) from exc
    log.info("redis_connectivity_ok")

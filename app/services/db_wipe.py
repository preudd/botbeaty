"""Полная очистка данных бизнес-таблиц (схема Alembic не трогается)."""

import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings

log = logging.getLogger(__name__)

_WIPE_TABLES = (
    "appointments",
    "payments",
    "services",
    "subscriptions",
    "schedules",
    "masters",
    "clients",
    "salons",
)


async def wipe_all_business_data(session: AsyncSession) -> None:
    if settings.uses_sqlite:
        await session.execute(text("PRAGMA foreign_keys = OFF"))
    try:
        for table in _WIPE_TABLES:
            await session.execute(text(f"DELETE FROM {table}"))
        if settings.uses_sqlite:
            try:
                await session.execute(text("DELETE FROM sqlite_sequence"))
            except Exception:
                pass
    finally:
        if settings.uses_sqlite:
            await session.execute(text("PRAGMA foreign_keys = ON"))
    log.warning("db_wipe_all_tables_completed")

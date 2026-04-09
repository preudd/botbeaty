from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, AsyncIterator

from app.core.config import settings

if TYPE_CHECKING:
    from redis.asyncio import Redis

log = logging.getLogger(__name__)

BOOKING_LOCK_TTL_SEC = 20


@asynccontextmanager
async def acquire_booking_lock(
    redis: Redis | None,
    master_id: int,
) -> AsyncIterator[bool]:
    """
    Per-master coarse lock for SQLite (and single-node) to reduce double-booking races.
    When redis is None, yields True (no distributed lock).
    """
    if redis is None:
        yield True
        return
    key = f"{settings.redis_key_prefix}book:{master_id}".encode()
    ok = await redis.set(key, b"1", nx=True, ex=BOOKING_LOCK_TTL_SEC)
    if not ok:
        log.warning("booking_redis_lock_busy master_id=%s", master_id)
    try:
        yield bool(ok)
    finally:
        if ok:
            try:
                await redis.delete(key)
            except Exception:
                log.debug("booking_redis_unlock_failed master_id=%s", master_id, exc_info=True)

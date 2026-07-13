"""Привязка аккаунтов мастера Telegram ↔ VK через одноразовый код."""

from __future__ import annotations

import json
import secrets
import string
from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import Channel
from app.repositories.master_repo import MasterRepository

_CODE_ALPHABET = string.ascii_uppercase + string.digits
_CODE_LEN = 8
_TTL_SEC = 600


@dataclass
class LinkCodePayload:
    master_id: int
    source_channel: str
    target_channel: str


def _redis_key(code: str) -> str:
    return f"{settings.redis_key_prefix}mlink:{code.upper()}"


def generate_link_code() -> str:
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LEN))


async def create_link_code(
    redis: Redis,
    *,
    master_id: int,
    source_channel: Channel | str,
    target_channel: Channel | str,
) -> str:
    src = source_channel.value if isinstance(source_channel, Channel) else source_channel
    tgt = target_channel.value if isinstance(target_channel, Channel) else target_channel
    for _ in range(10):
        code = generate_link_code()
        key = _redis_key(code)
        payload = json.dumps({
            "master_id": master_id,
            "source_channel": src,
            "target_channel": tgt,
        })
        if await redis.set(key, payload, nx=True, ex=_TTL_SEC):
            return code
    raise RuntimeError("link_code_generation_failed")


async def consume_link_code(redis: Redis, code: str) -> LinkCodePayload | None:
    key = _redis_key(code.strip())
    raw = await redis.get(key)
    if not raw:
        return None
    await redis.delete(key)
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    data = json.loads(raw)
    return LinkCodePayload(
        master_id=int(data["master_id"]),
        source_channel=str(data["source_channel"]),
        target_channel=str(data["target_channel"]),
    )


async def bind_channel_to_master(
    session: AsyncSession,
    *,
    master_id: int,
    target_channel: Channel | str,
    external_id: int,
) -> tuple[bool, str]:
    """
    Привязывает второй канал к существующему мастеру.
    Возвращает (ok, message).
    """
    repo = MasterRepository(session)
    master = await repo.get_by_id(master_id)
    if not master:
        return False, "Профиль мастера не найден."

    ch = target_channel if isinstance(target_channel, Channel) else Channel(target_channel)
    if ch == Channel.TELEGRAM:
        if master.telegram_id is not None:
            return False, "Telegram уже привязан к этому профилю."
        if await repo.channel_id_taken(Channel.TELEGRAM, external_id):
            return False, "Этот Telegram уже привязан к другому мастеру."
        master.telegram_id = external_id
        return True, "Telegram привязан к вашему профилю мастера."

    if ch == Channel.VK:
        if master.vk_user_id is not None:
            return False, "ВКонтакте уже привязан к этому профилю."
        if await repo.channel_id_taken(Channel.VK, external_id):
            return False, "Этот аккаунт ВК уже привязан к другому мастеру."
        master.vk_user_id = external_id
        return True, "ВКонтакте привязан к вашему профилю мастера."

    return False, "Неизвестный канал."

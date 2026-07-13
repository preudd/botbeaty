"""Определение роли пользователя (мастер/клиент) для любого канала."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import Channel
from app.models import Master
from app.repositories.master_repo import MasterRepository

Role = Literal["master", "client"]


@dataclass
class ResolvedRole:
    role: Role
    master: Master | None
    channel: Channel
    external_id: int


async def resolve_role(
    session: AsyncSession,
    *,
    channel: Channel | str,
    external_id: int,
) -> ResolvedRole:
    ch = channel if isinstance(channel, Channel) else Channel(channel)
    master = await MasterRepository(session).get_by_channel_id(ch, external_id)
    if master is not None:
        return ResolvedRole(role="master", master=master, channel=ch, external_id=external_id)
    return ResolvedRole(role="client", master=None, channel=ch, external_id=external_id)

"""Согласие на обработку ПДн (клиенты записи)."""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import Channel
from app.models import Client
from app.repositories.client_repo import ClientRepository


def client_has_pdn_consent(client: Client | None) -> bool:
    return client is not None and bool(client.pdn_consent)


async def load_client(
    session: AsyncSession,
    external_id: int,
    *,
    channel: Channel | str = Channel.TELEGRAM,
) -> Client | None:
    return await ClientRepository(session).get_by_channel_id(channel, external_id)


async def record_pdn_consent(
    session: AsyncSession,
    external_id: int,
    *,
    channel: Channel | str = Channel.TELEGRAM,
    username: str | None,
) -> Client:
    """Фиксирует согласие; при необходимости создаёт строку клиента."""
    repo = ClientRepository(session)
    now = dt.datetime.now(tz=ZoneInfo("UTC"))
    c = await repo.get_by_channel_id(channel, external_id)
    if c:
        c.pdn_consent = True
        c.pdn_consent_at = now
        if username is not None:
            c.username = username
        return c
    c = Client(
        pdn_consent=True,
        pdn_consent_at=now,
        username=username,
        name=None,
        phone=None,
    )
    await repo.add(c)
    await repo.ensure_identity(c, channel, external_id)
    return c


async def delete_client_and_related(
    session: AsyncSession,
    external_id: int,
    *,
    channel: Channel | str = Channel.TELEGRAM,
) -> bool:
    """Удаляет клиента; записи удаляются каскадом. Возвращает True, если строка была."""
    return await ClientRepository(session).delete_by_channel_id(channel, external_id)

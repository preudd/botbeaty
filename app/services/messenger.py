"""Доставка сообщений в Telegram и/или VK."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from app.core.constants import Channel
from app.models import Client, Master
from app.vk.utils import vk_random_id

if TYPE_CHECKING:
    from aiogram import Bot
    from vkbottle import API

log = logging.getLogger(__name__)


def client_external_id(client: Client, channel: Channel | str) -> int | None:
    ch = channel.value if isinstance(channel, Channel) else channel
    for ident in client.identities:
        if ident.channel == ch:
            return ident.external_id
    return None


def client_booking_channel(client: Client, appointment_source: str | None) -> Channel | None:
    if appointment_source:
        try:
            return Channel(appointment_source)
        except ValueError:
            pass
    if client.identities:
        try:
            return Channel(client.identities[0].channel)
        except ValueError:
            pass
    return None


class MessengerHub:
    def __init__(self, tg_bot: Bot | None = None, vk_api: API | None = None) -> None:
        self._tg = tg_bot
        self._vk = vk_api

    async def send_text(
        self,
        channel: Channel | str,
        external_id: int,
        text: str,
        *,
        keyboard: Any = None,
    ) -> bool:
        ch = channel.value if isinstance(channel, Channel) else channel
        try:
            if ch == Channel.TELEGRAM.value and self._tg is not None:
                await self._tg.send_message(external_id, text, reply_markup=keyboard)
                return True
            if ch == Channel.VK.value and self._vk is not None:
                kwargs: dict[str, Any] = {
                    "peer_id": external_id,
                    "message": text,
                    "random_id": vk_random_id(),
                }
                if keyboard is not None:
                    kwargs["keyboard"] = keyboard
                await self._vk.messages.send(**kwargs)
                return True
        except Exception:
            log.exception("messenger_send_failed channel=%s ext=%s", ch, external_id)
        return False

    async def send_to_master(self, master: Master, text: str, *, keyboard: Any = None) -> None:
        if master.telegram_id is not None:
            await self.send_text(Channel.TELEGRAM, master.telegram_id, text, keyboard=keyboard)
        if master.vk_user_id is not None:
            await self.send_text(Channel.VK, master.vk_user_id, text, keyboard=keyboard)

    async def send_to_client(
        self,
        client: Client,
        text: str,
        *,
        preferred_channel: Channel | str | None = None,
        keyboard: Any = None,
    ) -> None:
        seen: set[str] = set()
        channels: list[str] = []
        if preferred_channel is not None:
            ch = preferred_channel.value if isinstance(preferred_channel, Channel) else preferred_channel
            channels.append(ch)
            seen.add(ch)
        for ident in client.identities:
            if ident.channel not in seen:
                channels.append(ident.channel)
                seen.add(ident.channel)
        for i, ch in enumerate(channels):
            ext = client_external_id(client, ch)
            if ext is None:
                continue
            kb = keyboard if i == 0 else None
            await self.send_text(ch, ext, text, keyboard=kb)

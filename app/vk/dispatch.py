"""Диспетчеризация VK-событий (webhook и long poll)."""

from __future__ import annotations

import json
import logging
import re

from vkbottle.bot import Message

from app.core.config import settings
from app.vk.context import build_vk_context, close_vk_context
from app.vk.handlers.client_booking import handle_vk_booking_payload, handle_vk_booking_text
from app.vk.handlers.link import handle_vk_link_command
from app.vk.handlers.master_onboarding import (
    handle_vk_onboarding_payload,
    handle_vk_onboarding_text,
)
from app.vk.handlers.master_shell import handle_vk_master_command, handle_vk_master_menu
from app.vk.handlers.reminders import handle_vk_reminder_payload
from app.vk.middlewares.expired_subscription import VkExpiredSubscriptionGuard
from app.vk.start import handle_vk_start, is_vk_start_command
from app.vk.utils import vk_random_id

log = logging.getLogger(__name__)

_PAYLOAD_RE = re.compile(r'"cmd"\s*:\s*"([^"]+)"')


def extract_payload(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return str(data.get("cmd") or data.get("payload") or "")
    except json.JSONDecodeError:
        pass
    m = _PAYLOAD_RE.search(raw)
    return m.group(1) if m else None


async def dispatch_vk_message(bot, message: Message, *, redis, fsm, expired_guard: VkExpiredSubscriptionGuard) -> None:
    ctx = await build_vk_context(message.peer_id, message.from_id, redis, fsm)
    ctx.vk_api = bot.api
    try:
        text = (message.text or "").strip()
        payload = extract_payload(message.payload)

        if payload:
            if payload.startswith("rem:"):
                await handle_vk_reminder_payload(ctx, bot, payload)
                return
            if payload.startswith(("bk:", "s:", "d:", "c:", "t:")):
                if not await expired_guard.check(ctx, payload=payload):
                    return
                await handle_vk_booking_payload(ctx, bot, payload)
                return
            if payload.startswith("vonb:"):
                await handle_vk_onboarding_payload(ctx, bot, payload)
                return
            if payload.startswith(("menu:", "sub:")):
                if not await expired_guard.check(ctx, payload=payload):
                    return
                await handle_vk_master_menu(ctx, bot, payload)
                return
            if payload.startswith(("test_reset:", "client_reset:")) and settings.local_dev:
                from app.vk.handlers.common import handle_vk_reset_payload
                await handle_vk_reset_payload(ctx, bot, payload)
                return

        if not text:
            state = await fsm.get_state(message.from_id)
            if state and state.startswith("master:"):
                return
            if state and state.startswith("booking:"):
                if not await expired_guard.check(ctx):
                    return
                await handle_vk_booking_text(ctx, bot, text)
            return

        low = text.lower()
        if is_vk_start_command(text):
            ref = getattr(message, "ref", None)
            await handle_vk_start(ctx, bot, text, ref=ref)
            return

        if low.startswith("/master"):
            if not await expired_guard.check(ctx, text=text):
                return
            await handle_vk_master_command(ctx, bot, text)
            return

        if low.startswith("/link"):
            await handle_vk_link_command(ctx, bot, text)
            return

        if low.startswith("/cancel"):
            await fsm.clear(message.from_id)
            await bot.api.messages.send(peer_id=message.peer_id, message="Отменено.", random_id=vk_random_id())
            return

        if low.startswith("/privacy"):
            from app.core.legal_copy import privacy_command_text
            await bot.api.messages.send(peer_id=message.peer_id, message=privacy_command_text(), random_id=vk_random_id())
            return

        if settings.local_dev and low.startswith("/test_reset"):
            from app.vk.handlers.common import ask_vk_test_reset
            await ask_vk_test_reset(ctx, bot)
            return

        if settings.local_dev and low.startswith("/client_reset"):
            from app.vk.handlers.common import ask_vk_client_reset
            await ask_vk_client_reset(ctx, bot)
            return

        state = await fsm.get_state(message.from_id)
        if state and state.startswith("master:"):
            if await handle_vk_onboarding_text(ctx, bot, text):
                return
            if not await expired_guard.check(ctx, text=text):
                return
            return

        if state and state.startswith("booking:"):
            if not await expired_guard.check(ctx, text=text):
                return
            await handle_vk_booking_text(ctx, bot, text)
            return

        if ctx.role == "master":
            if not await expired_guard.check(ctx, text=text):
                return
            await handle_vk_master_menu(ctx, bot, text)
    except Exception:
        log.exception("vk_dispatch_failed peer=%s", message.peer_id)
    finally:
        await close_vk_context(ctx)

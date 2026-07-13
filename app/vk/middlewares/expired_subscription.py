from __future__ import annotations

import logging
import re
import time
from typing import Any

from app.core.config import settings
from app.services.subscription_service import SubscriptionService

log = logging.getLogger(__name__)

_SKIP_COMMANDS = frozenset({
    "/cancel", "/start", "/master", "/link", "/privacy", "/client_reset", "/test_reset",
})

_ALLOWED_PAYLOADS = frozenset({
    "sub:pay", "menu:sub", "test_reset:yes", "test_reset:no",
    "client_reset:ask", "client_reset:yes", "client_reset:no",
})


class VkExpiredSubscriptionGuard:
    def __init__(self) -> None:
        self._last_notify: dict[int, float] = {}

    async def check(self, ctx, *, text: str | None = None, payload: str | None = None) -> bool:
        if ctx.role != "master" or ctx.master is None:
            return True
        sub = await SubscriptionService(ctx.session).get_effective(ctx.master.id)
        if SubscriptionService(ctx.session).allows_booking(sub):
            return True
        if text:
            raw = text.strip()
            cmd = raw.split()[0].lower()
            if cmd in _SKIP_COMMANDS:
                return True
            if raw == "Подписка" or raw == "💳 Подписка":
                return True
        if payload and payload in _ALLOWED_PAYLOADS:
            return True
        await self._notify(ctx)
        return False

    async def _notify(self, ctx) -> None:
        from app.vk.keyboards.inline import master_main_kb, subscription_pay_kb

        now = time.monotonic()
        if now - self._last_notify.get(ctx.user_id, 0.0) < 1.5:
            return
        self._last_notify[ctx.user_id] = now
        api = ctx.vk_api
        if api is None:
            return
        try:
            await api.messages.send(
                peer_id=ctx.peer_id,
                message=(
                    "⚠️ Подписка неактивна или срок истёк — новые записи по ссылке недоступны.\n"
                    "Откройте «Подписка» и продлите доступ."
                ),
                keyboard=subscription_pay_kb(),
                random_id=0,
            )
            await api.messages.send(
                peer_id=ctx.peer_id,
                message="Доступно только продление подписки:",
                keyboard=master_main_kb(expired=True, local_dev=settings.local_dev),
                random_id=0,
            )
        except Exception:
            log.warning("vk_expired_guard_notify_failed", exc_info=True)

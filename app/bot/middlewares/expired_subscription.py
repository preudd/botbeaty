import logging
import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, Update

from app.bot.keyboards.inline import subscription_pay_kb
from app.bot.keyboards.reply import (
    SUBSCRIPTION_MENU_TEXT,
    TEST_RESET_MENU_TEXT,
    CLIENT_RESET_MENU_TEXT,
)
from app.core.config import settings
from app.services.subscription_service import SubscriptionService

log = logging.getLogger(__name__)

_MIN_INTERVAL_SEC = 1.5

_SKIP_MESSAGE_COMMANDS = frozenset({
    "/cancel",
    "/start",
    "/master",
    "/deletebd",
    "/deletedb",
    "/privacy",
    "/delete_me",
    "/client_reset",
    "/test_reset",
    "/debug_pay",
})

_EXPIRED_ALLOWED_CALLBACKS = frozenset({
    "sub:pay",
    "test_reset:yes",
    "test_reset:no",
    "client_reset:ask",
    "client_reset:yes",
    "client_reset:no",
})

SUBSCRIPTION_EXPIRED_TEXT = (
    "⚠️ Подписка неактивна или срок истёк — новые записи по ссылке недоступны.\n"
    "Откройте «Подписка» в меню и продлите доступ."
)


def _unwrap_interaction(event: TelegramObject) -> CallbackQuery | Message | None:
    if isinstance(event, Update):
        if event.callback_query is not None:
            return event.callback_query
        if event.message is not None:
            return event.message
        return None
    if isinstance(event, (CallbackQuery, Message)):
        return event
    return None


def _expired_allowed_message_text(text: str) -> bool:
    raw = text.strip()
    if raw == SUBSCRIPTION_MENU_TEXT:
        return True
    if settings.local_dev and raw in (TEST_RESET_MENU_TEXT, CLIENT_RESET_MENU_TEXT):
        return True
    return False


class ExpiredSubscriptionNotifyMiddleware(BaseMiddleware):
    """
    Блокирует действия мастера без активной подписки.
    Доступны только «Подписка», оплата (sub:pay) и в LOCAL_DEV — сброс для теста.
    """

    def __init__(self) -> None:
        self._last_notify_mono: dict[int, float] = {}

    async def _notify_blocked(self, bot, chat_id: int, master_tg_id: int) -> None:
        now = time.monotonic()
        last = self._last_notify_mono.get(master_tg_id, 0.0)
        if now - last < _MIN_INTERVAL_SEC:
            return
        self._last_notify_mono[master_tg_id] = now
        try:
            from app.bot.keyboards.reply import master_expired_kb

            await bot.send_message(
                chat_id,
                SUBSCRIPTION_EXPIRED_TEXT,
                reply_markup=subscription_pay_kb(),
            )
            await bot.send_message(
                chat_id,
                "Доступно только продление подписки:",
                reply_markup=master_expired_kb(local_dev=settings.local_dev),
            )
        except Exception:
            log.warning("expired_subscription_mw_send_failed", exc_info=True)

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if data.get("role") != "master":
            return await handler(event, data)

        master = data.get("master")
        session = data.get("session")
        bot = data.get("bot")
        if master is None or session is None or bot is None:
            return await handler(event, data)

        sub_svc = SubscriptionService(session)
        sub = await sub_svc.get_effective(master.id)
        if sub_svc.allows_booking(sub):
            return await handler(event, data)

        inner = _unwrap_interaction(event)
        if inner is None:
            return await handler(event, data)

        if isinstance(inner, CallbackQuery):
            cb_data = inner.data or ""
            if cb_data in _EXPIRED_ALLOWED_CALLBACKS:
                return await handler(event, data)
            user = inner.from_user
            master_key = user.id if user else master.id
            chat_id = inner.message.chat.id if inner.message else (master.telegram_id or master_key)
            await inner.answer("Подписка неактивна. Продлите доступ.", show_alert=True)
            await self._notify_blocked(bot, chat_id, master_key)
            return None

        if isinstance(inner, Message) and inner.text:
            raw = inner.text.strip()
            cmd = raw.split()[0].split("@")[0].lower()
            if cmd in _SKIP_MESSAGE_COMMANDS:
                return await handler(event, data)
            if _expired_allowed_message_text(raw):
                return await handler(event, data)
            await self._notify_blocked(bot, inner.chat.id, inner.from_user.id)
            return None

        return await handler(event, data)

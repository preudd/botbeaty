import logging
import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, Update

from app.bot.keyboards.reply import MASTER_MAIN_MENU_TEXTS
from app.services.subscription_service import SubscriptionService

log = logging.getLogger(__name__)

# Минимальный интервал между повторами, чтобы один клик не дал два сообщения
_MIN_INTERVAL_SEC = 1.5

_SKIP_MESSAGE_COMMANDS = frozenset({"/cancel", "/start", "/deletebd", "/deletedb"})


def _unwrap_interaction(event: TelegramObject) -> CallbackQuery | Message | None:
    """У dp.update.middleware событие — это Update, а не CallbackQuery/Message."""
    if isinstance(event, Update):
        if event.callback_query is not None:
            return event.callback_query
        if event.message is not None:
            return event.message
        return None
    if isinstance(event, (CallbackQuery, Message)):
        return event
    return None


def _message_triggers_notify(message: Message) -> bool:
    if not message.text:
        return False
    raw = message.text.strip()
    if not raw:
        return False
    cmd = raw.split()[0].split("@")[0].lower()
    if cmd in _SKIP_MESSAGE_COMMANDS:
        return False
    if raw in MASTER_MAIN_MENU_TEXTS:
        return True
    if raw.startswith("/"):
        return True
    return False


class ExpiredSubscriptionNotifyMiddleware(BaseMiddleware):
    """
    Если у мастера нет действующей подписки (запись закрыта),
    при нажатии inline-кнопок или пунктов меню отправляет напоминание продлить подписку.
    Размещать после RoleMiddleware.
    """

    def __init__(self) -> None:
        self._last_notify_mono: dict[int, float] = {}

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

        inner = _unwrap_interaction(event)
        fire = False
        if isinstance(inner, CallbackQuery):
            fire = True
        elif isinstance(inner, Message):
            fire = _message_triggers_notify(inner)

        if not fire:
            return await handler(event, data)

        sub_svc = SubscriptionService(session)
        sub = await sub_svc.get_effective(master.id)
        if sub_svc.allows_booking(sub):
            return await handler(event, data)

        now = time.monotonic()
        last = self._last_notify_mono.get(master.telegram_id, 0.0)
        if now - last >= _MIN_INTERVAL_SEC:
            self._last_notify_mono[master.telegram_id] = now
            try:
                await bot.send_message(
                    master.telegram_id,
                    "⚠️ Подписка неактивна или срок истёк — новые записи по ссылке недоступны.\n"
                    "Откройте «Подписка» в меню и продлите доступ.",
                )
            except Exception:
                log.warning("expired_subscription_mw_send_failed", exc_info=True)

        return await handler(event, data)

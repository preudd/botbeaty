from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware, Bot
from aiogram.types import Message, TelegramObject, Update

from app.bot.keyboards.reply import MASTER_MAIN_MENU_TEXTS
from app.services.chat_proxy_service import ChatProxyService

_PROXY_BYPASS_COMMANDS = frozenset(
    {
        "/start",
        "/cancel",
        "/master",
        "/preview_client",
        "/deletebd",
        "/deletedb",
        "/test_reset",
    }
)


class ChatProxyMiddleware(BaseMiddleware):
    def __init__(self, chat_proxy: ChatProxyService) -> None:
        self._proxy = chat_proxy

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        msg: Message | None
        if isinstance(event, Update):
            msg = event.message
        elif isinstance(event, Message):
            msg = event
        else:
            return await handler(event, data)

        if msg is None:
            return await handler(event, data)

        bot: Bot = data["bot"]
        user = msg.from_user
        if not user:
            return await handler(event, data)

        peer = await self._proxy.get_peer(user.id)
        if peer is None:
            return await handler(event, data)

        text = msg.text or ""
        stripped = text.strip()

        is_master = await self._proxy.redis.get(self._proxy._km(user.id)) is not None

        if stripped in MASTER_MAIN_MENU_TEXTS:
            await self._proxy.clear_for_user(user.id)
            await bot.send_message(peer, "Собеседник завершил диалог.")
            return await handler(event, data)
        if text.startswith("/"):
            cmd = text.split()[0].split("@")[0].lower()
            if cmd in ("/cancel_chat", "/exit"):
                await self._proxy.clear_for_user(user.id)
                await bot.send_message(msg.chat.id, "Диалог завершён.")
                await bot.send_message(peer, "Собеседник завершил диалог.")
                return None
            if cmd in _PROXY_BYPASS_COMMANDS or cmd.startswith("/ap_"):
                await self._proxy.clear_for_user(user.id)
                await bot.send_message(peer, "Собеседник завершил диалог.")
                return await handler(event, data)

        tag = "Мастер" if is_master else "Клиент"
        if msg.text:
            await bot.send_message(peer, f"💬 {tag}:\n{msg.text}")
        else:
            await bot.copy_message(peer, msg.chat.id, msg.message_id)
        return None

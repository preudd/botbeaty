from typing import Any, Awaitable, Callable, Literal

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.repositories.master_repo import MasterRepository

Role = Literal["master", "client"]


class RoleMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        # DbSessionMiddleware must run before this one.
        session = data.get("session")
        user = data.get("event_from_user")
        role: Role = "client"
        master = None
        if session is not None and user is not None:
            master = await MasterRepository(session).get_by_telegram_id(user.id)
            if master is not None:
                role = "master"
        data["role"] = role
        data["master"] = master
        return await handler(event, data)


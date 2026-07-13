from typing import Any, Awaitable, Callable, Literal

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.core.constants import Channel
from app.services.role_resolver import resolve_role

Role = Literal["master", "client"]


class RoleMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        session = data.get("session")
        user = data.get("event_from_user")
        role: Role = "client"
        master = None
        if session is not None and user is not None:
            resolved = await resolve_role(
                session, channel=Channel.TELEGRAM, external_id=user.id,
            )
            role = resolved.role
            master = resolved.master
        data["role"] = role
        data["master"] = master
        return await handler(event, data)

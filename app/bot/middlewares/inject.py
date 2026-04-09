from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject


class InjectMiddleware(BaseMiddleware):
    def __init__(self, **kwargs: Any) -> None:
        self._kwargs = kwargs

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        data.update(self._kwargs)
        return await handler(event, data)

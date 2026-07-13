"""Простое FSM-хранилище для VK (память или Redis)."""

from __future__ import annotations

import json
from typing import Any

from app.core.config import settings


class VkFsmStorage:
    def __init__(self, redis=None) -> None:
        self._redis = redis
        self._mem: dict[int, dict[str, Any]] = {}

    def _key(self, peer_id: int) -> str:
        return f"{settings.redis_key_prefix}vkfsm:{peer_id}"

    async def get_data(self, peer_id: int) -> dict[str, Any]:
        if self._redis is not None:
            raw = await self._redis.get(self._key(peer_id))
            if raw:
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8")
                return json.loads(raw)
            return {}
        return dict(self._mem.get(peer_id, {}))

    async def set_data(self, peer_id: int, data: dict[str, Any]) -> None:
        if self._redis is not None:
            await self._redis.set(self._key(peer_id), json.dumps(data, ensure_ascii=False), ex=86400)
        else:
            self._mem[peer_id] = dict(data)

    async def update_data(self, peer_id: int, **kwargs: Any) -> dict[str, Any]:
        data = await self.get_data(peer_id)
        data.update(kwargs)
        await self.set_data(peer_id, data)
        return data

    async def get_state(self, peer_id: int) -> str | None:
        data = await self.get_data(peer_id)
        st = data.get("_state")
        return str(st) if st else None

    async def set_state(self, peer_id: int, state: str | None) -> None:
        data = await self.get_data(peer_id)
        if state is None:
            data.pop("_state", None)
        else:
            data["_state"] = state
        await self.set_data(peer_id, data)

    async def clear(self, peer_id: int) -> None:
        if self._redis is not None:
            await self._redis.delete(self._key(peer_id))
        else:
            self._mem.pop(peer_id, None)

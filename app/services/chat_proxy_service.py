import logging
from dataclasses import dataclass

from redis.asyncio import Redis

from app.core.config import settings

log = logging.getLogger(__name__)


@dataclass
class ChatProxyService:
    redis: Redis

    def _km(self, master_tg: int) -> str:
        return f"{settings.redis_key_prefix}proxy:m:{master_tg}"

    def _kc(self, client_tg: int) -> str:
        return f"{settings.redis_key_prefix}proxy:c:{client_tg}"

    async def bind(self, master_tg: int, client_tg: int, ttl_sec: int = 86400) -> None:
        await self.redis.set(self._km(master_tg), str(client_tg), ex=ttl_sec)
        await self.redis.set(self._kc(client_tg), str(master_tg), ex=ttl_sec)

    async def get_peer(self, telegram_id: int) -> int | None:
        raw = await self.redis.get(self._km(telegram_id))
        if raw:
            return int(raw)
        raw = await self.redis.get(self._kc(telegram_id))
        if raw:
            return int(raw)
        return None

    async def clear_for_user(self, telegram_id: int) -> None:
        m_side = await self.redis.get(self._km(telegram_id))
        c_side = await self.redis.get(self._kc(telegram_id))
        await self.redis.delete(self._km(telegram_id))
        await self.redis.delete(self._kc(telegram_id))
        if m_side:
            await self.redis.delete(self._kc(int(m_side)))
        if c_side:
            await self.redis.delete(self._km(int(c_side)))

    async def is_proxying(self, telegram_id: int) -> bool:
        return await self.get_peer(telegram_id) is not None

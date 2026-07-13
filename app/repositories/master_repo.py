from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import Channel
from app.models import Master


class MasterRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, master_id: int) -> Master | None:
        return await self._session.get(Master, master_id)

    async def get_by_telegram_id(self, telegram_id: int) -> Master | None:
        r = await self._session.execute(select(Master).where(Master.telegram_id == telegram_id))
        return r.scalars().first()

    async def get_by_vk_user_id(self, vk_user_id: int) -> Master | None:
        r = await self._session.execute(select(Master).where(Master.vk_user_id == vk_user_id))
        return r.scalars().first()

    async def get_by_channel_id(self, channel: Channel | str, external_id: int) -> Master | None:
        ch = channel.value if isinstance(channel, Channel) else channel
        if ch == Channel.TELEGRAM.value:
            return await self.get_by_telegram_id(external_id)
        if ch == Channel.VK.value:
            return await self.get_by_vk_user_id(external_id)
        return None

    async def get_by_slug(self, slug: str) -> Master | None:
        r = await self._session.execute(select(Master).where(Master.slug == slug))
        return r.scalars().first()

    async def slug_exists(self, slug: str) -> bool:
        r = await self._session.execute(select(Master.id).where(Master.slug == slug).limit(1))
        return r.first() is not None

    async def channel_id_taken(
        self, channel: Channel | str, external_id: int, *, exclude_master_id: int | None = None,
    ) -> bool:
        ch = channel.value if isinstance(channel, Channel) else channel
        q = select(Master.id)
        if ch == Channel.TELEGRAM.value:
            q = q.where(Master.telegram_id == external_id)
        elif ch == Channel.VK.value:
            q = q.where(Master.vk_user_id == external_id)
        else:
            return False
        if exclude_master_id is not None:
            q = q.where(Master.id != exclude_master_id)
        r = await self._session.execute(q.limit(1))
        return r.first() is not None

    async def add(self, master: Master) -> Master:
        self._session.add(master)
        await self._session.flush()
        return master

    async def list_all(self) -> list[Master]:
        r = await self._session.execute(select(Master))
        return list(r.scalars().all())

    async def list_by_salon(self, salon_id: int) -> list[Master]:
        r = await self._session.execute(
            select(Master).where(Master.salon_id == salon_id).order_by(Master.id)
        )
        return list(r.scalars().all())

    async def list_with_any_channel_id(self) -> list[Master]:
        r = await self._session.execute(
            select(Master).where(
                or_(Master.telegram_id.isnot(None), Master.vk_user_id.isnot(None)),
            ),
        )
        return list(r.scalars().all())

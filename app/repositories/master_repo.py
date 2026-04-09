from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Master


class MasterRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, master_id: int) -> Master | None:
        return await self._session.get(Master, master_id)

    async def get_by_telegram_id(self, telegram_id: int) -> Master | None:
        r = await self._session.execute(select(Master).where(Master.telegram_id == telegram_id))
        return r.scalars().first()

    async def get_by_slug(self, slug: str) -> Master | None:
        r = await self._session.execute(select(Master).where(Master.slug == slug))
        return r.scalars().first()

    async def slug_exists(self, slug: str) -> bool:
        r = await self._session.execute(select(Master.id).where(Master.slug == slug).limit(1))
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

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Service


class ServiceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_master(self, master_id: int) -> list[Service]:
        r = await self._session.execute(
            select(Service).where(Service.master_id == master_id).order_by(Service.id)
        )
        return list(r.scalars().all())

    async def get_by_id_for_master(self, service_id: int, master_id: int) -> Service | None:
        r = await self._session.execute(
            select(Service).where(Service.id == service_id, Service.master_id == master_id).limit(1)
        )
        return r.scalars().first()

    async def delete(self, service: Service) -> None:
        await self._session.delete(service)

    async def add(self, service: Service) -> Service:
        self._session.add(service)
        await self._session.flush()
        return service

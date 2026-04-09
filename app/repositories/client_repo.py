from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Client


class ClientRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_telegram_id(self, telegram_id: int) -> Client | None:
        r = await self._session.execute(select(Client).where(Client.telegram_id == telegram_id))
        return r.scalars().first()

    async def add(self, client: Client) -> Client:
        self._session.add(client)
        await self._session.flush()
        return client

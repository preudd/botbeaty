import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import SalonMode
from app.models import Master, Salon


def generate_invite_token() -> str:
    return secrets.token_hex(8).lower()


class SalonRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, salon_id: int) -> Salon | None:
        return await self._session.get(Salon, salon_id)

    async def get_by_invite_token(self, token: str) -> Salon | None:
        r = await self._session.execute(select(Salon).where(Salon.invite_token == token).limit(1))
        return r.scalars().first()

    async def add(self, salon: Salon) -> Salon:
        self._session.add(salon)
        await self._session.flush()
        return salon

    async def ensure_multi_invite(self, salon: Salon) -> None:
        if salon.mode != SalonMode.MULTI:
            return
        if not salon.invite_token:
            salon.invite_token = generate_invite_token()
            await self._session.flush()

    async def rotate_invite(self, salon: Salon) -> str:
        salon.invite_token = generate_invite_token()
        await self._session.flush()
        return salon.invite_token

    async def count_masters(self, salon_id: int) -> int:
        from sqlalchemy import func

        r = await self._session.execute(
            select(func.count()).select_from(Master).where(Master.salon_id == salon_id)
        )
        return int(r.scalar() or 0)

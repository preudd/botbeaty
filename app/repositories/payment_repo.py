from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Payment


class PaymentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_yookassa_id(self, payment_id: str) -> Payment | None:
        r = await self._session.execute(select(Payment).where(Payment.payment_id == payment_id))
        return r.scalars().first()

    async def add(self, payment: Payment) -> Payment:
        self._session.add(payment)
        await self._session.flush()
        return payment

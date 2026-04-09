from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import SubscriptionStatus
from app.models import Subscription


class SubscriptionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_latest_for_master(self, master_id: int) -> Subscription | None:
        r = await self._session.execute(
            select(Subscription)
            .where(Subscription.master_id == master_id)
            .order_by(Subscription.expires_at.desc())
            .limit(1)
        )
        return r.scalars().first()

    async def add(self, sub: Subscription) -> Subscription:
        self._session.add(sub)
        await self._session.flush()
        return sub

    async def list_expiring_between(
        self,
        start: datetime,
        end: datetime,
        statuses: list[str],
    ) -> list[Subscription]:
        r = await self._session.execute(
            select(Subscription)
            .where(
                Subscription.status.in_(statuses),
                Subscription.expires_at >= start,
                Subscription.expires_at < end,
            )
        )
        return list(r.scalars().all())

    async def list_expiring_between_loaded(
        self,
        start: datetime,
        end: datetime,
        statuses: list[str],
    ) -> list[Subscription]:
        r = await self._session.execute(
            select(Subscription)
            .options(selectinload(Subscription.master))
            .where(
                Subscription.status.in_(statuses),
                Subscription.expires_at >= start,
                Subscription.expires_at < end,
            )
        )
        return list(r.scalars().unique().all())

    async def list_master_ids_with_valid_subscription(self, now: datetime) -> list[int]:
        r = await self._session.execute(
            select(Subscription.master_id)
            .where(
                Subscription.expires_at > now,
                Subscription.status != SubscriptionStatus.EXPIRED.value,
            )
            .distinct()
        )
        return [row[0] for row in r.all()]

    async def mark_expired_past(self, now: datetime) -> int:
        """Помечает просроченные подписки. Для уведомлений используйте mark_expired_past_master_ids."""
        mids = await self.mark_expired_past_master_ids(now)
        return len(mids)

    async def mark_expired_past_master_ids(self, now: datetime) -> list[int]:
        """Возвращает master_id (PK), у которых подписка переведена в expired в этом вызове."""
        from sqlalchemy import update

        sel = (
            select(Subscription.master_id)
            .where(
                Subscription.expires_at < now,
                Subscription.status != SubscriptionStatus.EXPIRED.value,
            )
            .distinct()
        )
        r = await self._session.execute(sel)
        mids = [row[0] for row in r.all()]
        if not mids:
            return []
        await self._session.execute(
            update(Subscription)
            .where(
                Subscription.expires_at < now,
                Subscription.status != SubscriptionStatus.EXPIRED.value,
            )
            .values(status=SubscriptionStatus.EXPIRED.value)
        )
        return mids

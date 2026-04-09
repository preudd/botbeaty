import datetime as dt
import logging
from dataclasses import dataclass
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import PlanType, SubscriptionStatus
from app.models import Subscription
from app.repositories.master_repo import MasterRepository
from app.repositories.subscription_repo import SubscriptionRepository
from app.services.subscription_plans import get_plan
from app.utils.timeutils import to_utc, utc_now

log = logging.getLogger(__name__)


@dataclass
class SubscriptionService:
    session: AsyncSession

    async def get_effective(self, master_id: int) -> Subscription | None:
        repo = SubscriptionRepository(self.session)
        return await repo.get_latest_for_master(master_id)

    def allows_booking(self, sub: Subscription | None) -> bool:
        if sub is None:
            return False
        now = utc_now()
        expires = to_utc(sub.expires_at)
        if expires <= now:
            return False
        if sub.status == SubscriptionStatus.EXPIRED.value:
            return False
        return True

    async def create_trial(self, master_id: int, plan_type: str | None = None) -> Subscription:
        repo = SubscriptionRepository(self.session)
        now = utc_now()
        plan = get_plan(plan_type or PlanType.SOLO.value)
        sub = Subscription(
            master_id=master_id,
            plan_type=plan.plan_type,
            max_masters=plan.max_masters,
            price=plan.price_rub,
            status=SubscriptionStatus.TRIAL.value,
            expires_at=now + dt.timedelta(days=settings.trial_days),
        )
        await repo.add(sub)
        log.info("subscription_trial_created master_id=%s until=%s", master_id, sub.expires_at)
        return sub

    async def extend_paid(self, master_id: int, plan_type: str | None = None) -> Subscription:
        repo = SubscriptionRepository(self.session)
        current = await repo.get_latest_for_master(master_id)
        now = utc_now()
        cur_exp = to_utc(current.expires_at) if current else None
        if current and cur_exp and cur_exp > now:
            new_expires = cur_exp + dt.timedelta(days=settings.subscription_extend_days)
        else:
            new_expires = now + dt.timedelta(days=settings.subscription_extend_days)
        plan = get_plan(plan_type or (current.plan_type if current else PlanType.SOLO.value))
        sub = Subscription(
            master_id=master_id,
            plan_type=plan.plan_type,
            max_masters=plan.max_masters,
            price=plan.price_rub,
            status=SubscriptionStatus.ACTIVE.value,
            expires_at=new_expires,
        )
        await repo.add(sub)
        log.info("subscription_extended master_id=%s until=%s", master_id, sub.expires_at)
        return sub

    async def mark_expired_batch(self) -> list[int]:
        """Помечает просроченные подписки; возTelegram ID мастеров, у которых статус изменился."""
        repo = SubscriptionRepository(self.session)
        mids = await repo.mark_expired_past_master_ids(utc_now())
        if not mids:
            return []
        mrepo = MasterRepository(self.session)
        telegram_ids: list[int] = []
        for mid in mids:
            m = await mrepo.get_by_id(mid)
            if m:
                telegram_ids.append(m.telegram_id)
        log.info("subscriptions_marked_expired masters=%s", mids)
        return telegram_ids

    async def list_expiring_for_warning(self) -> list[Subscription]:
        repo = SubscriptionRepository(self.session)
        now = utc_now()
        start = now
        end = now + dt.timedelta(days=settings.subscription_warning_days_before)
        return await repo.list_expiring_between(
            start,
            end,
            [SubscriptionStatus.TRIAL.value, SubscriptionStatus.ACTIVE.value],
        )

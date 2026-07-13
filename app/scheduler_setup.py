import datetime as dt
import logging
from zoneinfo import ZoneInfo

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from redis.asyncio import Redis

from app.core.config import settings
from app.core.constants import SubscriptionStatus
from app.db.session import async_session_factory
from app.repositories.appointment_repo import AppointmentRepository
from app.repositories.master_repo import MasterRepository
from app.repositories.subscription_repo import SubscriptionRepository
from app.services.notification_service import NotificationService
from app.services.subscription_service import SubscriptionService
from app.utils.timeutils import local_day_bounds_utc, utc_now

log = logging.getLogger(__name__)


async def _reminder_tick(bot: Bot, vk_api=None) -> None:
    async with async_session_factory() as session:
        now = utc_now()
        repo = AppointmentRepository(session)
        notifier = NotificationService(bot, vk_api=vk_api)

        w24s = now + dt.timedelta(hours=24, minutes=-10)
        w24e = now + dt.timedelta(hours=24, minutes=10)
        for appt in await repo.iter_for_reminders(w24s, w24e, "reminded_at_24h"):
            if not appt.client or not appt.master or not appt.service:
                continue
            mt = appt.master.timezone or settings.default_master_timezone
            await notifier.notify_client_reminder_interactive(appointment=appt, kind="24h")
            appt.reminded_at_24h = now

        w2s = now + dt.timedelta(hours=2, minutes=-10)
        w2e = now + dt.timedelta(hours=2, minutes=10)
        for appt in await repo.iter_for_reminders(w2s, w2e, "reminded_at_2h"):
            if not appt.client or not appt.master or not appt.service:
                continue
            mt = appt.master.timezone or settings.default_master_timezone
            await notifier.notify_client_reminder_interactive(appointment=appt, kind="2h")
            appt.reminded_at_2h = now

        await session.commit()


async def _expire_subscriptions(bot: Bot, vk_api=None) -> None:
    async with async_session_factory() as session:
        masters = await SubscriptionService(session).mark_expired_batch()
        await session.commit()
    if not masters:
        return
    notifier = NotificationService(bot, vk_api=vk_api)
    for m in masters:
        await notifier.notify_subscription_expired(m)


async def _subscription_warn_tick(bot: Bot, redis: Redis, vk_api=None) -> None:
    now = utc_now()
    win = dt.timedelta(minutes=30)
    target = now + dt.timedelta(days=settings.subscription_warning_days_before)
    async with async_session_factory() as session:
        repo = SubscriptionRepository(session)
        subs = await repo.list_expiring_between_loaded(
            target - win,
            target + win,
            [SubscriptionStatus.TRIAL.value, SubscriptionStatus.ACTIVE.value],
        )
        notifier = NotificationService(bot, vk_api=vk_api)
        for sub in subs:
            if sub.master is None:
                continue
            key = (
                f"{settings.redis_key_prefix}swarn:{sub.master_id}:"
                f"{sub.expires_at.isoformat()}"
            )
            if await redis.set(key, "1", nx=True, ex=86400 * 4):
                await notifier.notify_subscription_warning(
                    sub.master,
                    sub.expires_at,
                )
        await session.commit()


async def _daily_master_digest(bot: Bot, vk_api=None) -> None:
    now = utc_now()
    async with async_session_factory() as session:
        sub_repo = SubscriptionRepository(session)
        mids = await sub_repo.list_master_ids_with_valid_subscription(now)
        mrepo = MasterRepository(session)
        ap_repo = AppointmentRepository(session)
        notifier = NotificationService(bot, vk_api=vk_api)
        for mid in mids:
            m = await mrepo.get_by_id(mid)
            if not m:
                continue
            tz = m.timezone or settings.default_master_timezone
            local_today = now.astimezone(ZoneInfo(tz)).date()
            start_utc, end_utc = local_day_bounds_utc(local_today, tz)
            n = await ap_repo.count_booked_for_master_between(m.id, start_utc, end_utc)
            await notifier.notify_master_daily_digest(m, n)
        await session.commit()


def setup_scheduler(bot: Bot, redis: Redis, vk_api=None) -> AsyncIOScheduler:
    sched = AsyncIOScheduler(timezone=settings.timezone)
    sched.add_job(
        _reminder_tick,
        IntervalTrigger(minutes=2),
        args=[bot, vk_api],
        id="reminders",
        replace_existing=True,
    )
    sched.add_job(
        _expire_subscriptions,
        IntervalTrigger(minutes=15),
        args=[bot, vk_api],
        id="expire_subscriptions",
        replace_existing=True,
    )
    sched.add_job(
        _subscription_warn_tick,
        IntervalTrigger(hours=1),
        args=[bot, redis, vk_api],
        id="subscription_warn",
        replace_existing=True,
    )
    sched.add_job(
        _daily_master_digest,
        CronTrigger(
            hour=settings.master_daily_digest_hour,
            minute=settings.master_daily_digest_minute,
            timezone=settings.timezone,
        ),
        args=[bot, vk_api],
        id="daily_digest",
        replace_existing=True,
    )
    return sched

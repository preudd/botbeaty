from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from aiogram import Bot
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import AppointmentStatus
from app.models import Appointment, Client, Master, Service
from app.core.config import settings
from app.repositories.appointment_repo import AppointmentRepository
from app.repositories.client_repo import ClientRepository
from app.services.booking_lock import acquire_booking_lock
from app.services.notification_service import NotificationService
from app.utils.timeutils import add_minutes

if TYPE_CHECKING:
    from redis.asyncio import Redis

log = logging.getLogger(__name__)


@dataclass
class BookingService:
    session: AsyncSession
    bot: Bot
    redis: Redis | None = None

    async def ensure_client(
        self,
        telegram_id: int,
        display_name: str | None,
        *,
        phone: str | None = None,
        username: str | None = None,
    ) -> Client:
        repo = ClientRepository(self.session)
        c = await repo.get_by_telegram_id(telegram_id)
        if c:
            if display_name and c.name != display_name:
                c.name = display_name
            if phone:
                c.phone = phone
            if username is not None:
                c.username = username
            return c
        c = Client(
            telegram_id=telegram_id,
            name=display_name,
            phone=phone,
            username=username,
        )
        await repo.add(c)
        return c

    async def create_appointment(
        self,
        *,
        master: Master,
        client: Client,
        service: Service,
        start_utc: dt.datetime,
        client_note: str | None = None,
    ) -> Appointment | None:
        if start_utc.tzinfo is None:
            raise ValueError("start_must_be_tz_aware")
        end_utc = add_minutes(start_utc, service.duration_minutes)
        buffer = settings.slot_buffer_minutes

        redis_for_booking = self.redis if settings.uses_sqlite else None
        async with acquire_booking_lock(redis_for_booking, master.id) as redis_ok:
            if redis_for_booking is not None and not redis_ok:
                return None

            if not settings.uses_sqlite:
                await self.session.execute(
                    text("SELECT pg_advisory_xact_lock(hashtext(cast(:mid as text)))"),
                    {"mid": str(master.id)},
                )

            appts = AppointmentRepository(self.session)
            await appts.lock_master_bookings_overlap(
                master.id, start_utc, end_utc, buffer_minutes=buffer,
            )
            if await appts.has_conflict(master.id, start_utc, end_utc, buffer):
                log.warning("booking_conflict master=%s start=%s", master.id, start_utc)
                return None

            appt = Appointment(
                master_id=master.id,
                client_id=client.id,
                service_id=service.id,
                start_time=start_utc,
                end_time=end_utc,
                status=AppointmentStatus.BOOKED.value,
                client_note=(client_note or None),
            )
            await appts.add(appt)

            stmt = (
                select(Appointment)
                .where(Appointment.id == appt.id)
                .options(
                    selectinload(Appointment.service),
                    selectinload(Appointment.client),
                    selectinload(Appointment.master),
                )
            )
            r = await self.session.execute(stmt)
            appt_full = r.scalar_one()

        notifier = NotificationService(self.bot)
        await notifier.notify_master_new_booking(
            master_telegram_id=master.telegram_id,
            appointment=appt_full,
        )

        log.info("booking_created id=%s master=%s client=%s", appt.id, master.id, client.id)
        return appt

    async def cancel_appointment(
        self, appt: Appointment, reason: str | None = None,
    ) -> None:
        appt_full = await AppointmentRepository(self.session).get_by_id_loaded(appt.id)
        repo = AppointmentRepository(self.session)
        await repo.cancel(appt)
        log.info("booking_cancelled id=%s reason=%s", appt.id, reason or "—")

        if appt_full:
            notifier = NotificationService(self.bot)
            if appt_full.master:
                await notifier.notify_master_cancelled_booking(
                    master_telegram_id=appt_full.master.telegram_id,
                    appointment=appt_full,
                    reason=reason,
                )
            if appt_full.client:
                await notifier.notify_client_cancelled_booking(
                    appointment=appt_full,
                    reason=reason,
                )

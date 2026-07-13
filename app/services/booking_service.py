from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import AppointmentStatus, Channel
from app.models import Appointment, Client, Master, Service
from app.core.config import settings
from app.repositories.appointment_repo import AppointmentRepository
from app.repositories.client_repo import ClientRepository
from app.services.booking_lock import acquire_booking_lock
from app.services.messenger import MessengerHub
from app.services.notification_service import NotificationService
from app.utils.timeutils import add_minutes

if TYPE_CHECKING:
    from aiogram import Bot
    from redis.asyncio import Redis
    from vkbottle import API

log = logging.getLogger(__name__)


@dataclass
class BookingService:
    session: AsyncSession
    bot: Bot | None = None
    vk_api: API | None = None
    redis: Redis | None = None

    def _notifier(self) -> NotificationService:
        return NotificationService(self.bot, vk_api=self.vk_api)

    async def ensure_client(
        self,
        external_id: int,
        display_name: str | None,
        *,
        channel: Channel | str = Channel.TELEGRAM,
        phone: str | None = None,
        username: str | None = None,
    ) -> Client:
        repo = ClientRepository(self.session)
        c = await repo.get_by_channel_id(channel, external_id)
        if c:
            if display_name and c.name != display_name:
                c.name = display_name
            if phone:
                c.phone = phone
            if username is not None:
                c.username = username
            await repo.ensure_identity(c, channel, external_id)
            return c
        c = Client(
            name=display_name,
            phone=phone,
            username=username,
        )
        await repo.add(c)
        await repo.ensure_identity(c, channel, external_id)
        return c

    async def create_appointment(
        self,
        *,
        master: Master,
        client: Client,
        service: Service,
        start_utc: dt.datetime,
        client_note: str | None = None,
        source_channel: Channel | str | None = None,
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

            ch_val = None
            if source_channel is not None:
                ch_val = source_channel.value if isinstance(source_channel, Channel) else source_channel

            appt = Appointment(
                master_id=master.id,
                client_id=client.id,
                service_id=service.id,
                start_time=start_utc,
                end_time=end_utc,
                status=AppointmentStatus.BOOKED.value,
                client_note=(client_note or None),
                source_channel=ch_val,
            )
            await appts.add(appt)

            stmt = (
                select(Appointment)
                .where(Appointment.id == appt.id)
                .options(
                    selectinload(Appointment.service),
                    selectinload(Appointment.client).selectinload(Client.identities),
                    selectinload(Appointment.master),
                )
            )
            r = await self.session.execute(stmt)
            appt_full = r.scalar_one()

        await self._notifier().notify_master_new_booking(appointment=appt_full)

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
            notifier = self._notifier()
            if appt_full.master:
                await notifier.notify_master_cancelled_booking(
                    appointment=appt_full,
                    reason=reason,
                )
            if appt_full.client:
                await notifier.notify_client_cancelled_booking(
                    appointment=appt_full,
                    reason=reason,
                )

from datetime import datetime, timedelta

from sqlalchemy import Select, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import AppointmentStatus
from app.models import Appointment, Client


class AppointmentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _base_booked(self) -> Select:
        return select(Appointment).where(Appointment.status == AppointmentStatus.BOOKED)

    async def list_for_master_on_date(
        self,
        master_id: int,
        start_utc: datetime,
        end_utc: datetime,
    ) -> list[Appointment]:
        r = await self._session.execute(
            self._base_booked()
            .options(
                selectinload(Appointment.client),
                selectinload(Appointment.service),
            )
            .where(
                Appointment.master_id == master_id,
                Appointment.start_time >= start_utc,
                Appointment.start_time < end_utc,
            )
            .order_by(Appointment.start_time)
        )
        return list(r.scalars().unique().all())

    async def list_booked_overlapping_interval(
        self,
        master_id: int,
        interval_start_utc: datetime,
        interval_end_utc: datetime,
    ) -> list[Appointment]:
        r = await self._session.execute(
            self._base_booked()
            .where(
                Appointment.master_id == master_id,
                Appointment.start_time < interval_end_utc,
                Appointment.end_time > interval_start_utc,
            )
            .order_by(Appointment.start_time)
        )
        return list(r.scalars().all())

    async def get_by_id_for_master(self, appointment_id: int, master_id: int) -> Appointment | None:
        r = await self._session.execute(
            select(Appointment)
            .options(selectinload(Appointment.client), selectinload(Appointment.service))
            .where(Appointment.id == appointment_id, Appointment.master_id == master_id)
            .limit(1)
        )
        return r.scalars().first()

    async def get_by_id_loaded(self, appointment_id: int) -> Appointment | None:
        r = await self._session.execute(
            select(Appointment)
            .options(
                selectinload(Appointment.client).selectinload(Client.identities),
                selectinload(Appointment.service),
                selectinload(Appointment.master),
            )
            .where(Appointment.id == appointment_id)
            .limit(1)
        )
        return r.scalars().first()

    async def add(self, appt: Appointment) -> Appointment:
        self._session.add(appt)
        await self._session.flush()
        return appt

    async def has_conflict(
        self,
        master_id: int,
        start_utc: datetime,
        end_utc: datetime,
        buffer_minutes: int = 0,
        exclude_id: int | None = None,
    ) -> bool:
        buf = timedelta(minutes=buffer_minutes)
        end_check = end_utc + buf
        start_check = start_utc - buf
        cond = and_(
            Appointment.master_id == master_id,
            Appointment.status == AppointmentStatus.BOOKED,
            Appointment.start_time < end_check,
            Appointment.end_time > start_check,
        )
        if exclude_id is not None:
            cond = and_(cond, Appointment.id != exclude_id)
        r = await self._session.execute(select(Appointment.id).where(cond).limit(1))
        return r.first() is not None

    async def lock_master_bookings_overlap(
        self,
        master_id: int,
        start_utc: datetime,
        end_utc: datetime,
        *,
        buffer_minutes: int = 0,
    ) -> None:
        """Acquire row locks on overlapping booked appointments (serializable booking)."""
        buf = timedelta(minutes=buffer_minutes)
        start_check = start_utc - buf
        end_check = end_utc + buf
        await self._session.execute(
            select(Appointment.id)
            .where(
                Appointment.master_id == master_id,
                Appointment.status == AppointmentStatus.BOOKED,
                Appointment.start_time < end_check,
                Appointment.end_time > start_check,
            )
            .with_for_update()
        )

    async def cancel(self, appointment: Appointment) -> None:
        appointment.status = AppointmentStatus.CANCELLED

    async def count_booked_for_master_between(
        self,
        master_id: int,
        start_utc: datetime,
        end_utc: datetime,
    ) -> int:
        r = await self._session.execute(
            select(func.count())
            .select_from(Appointment)
            .where(
                Appointment.master_id == master_id,
                Appointment.status == AppointmentStatus.BOOKED,
                Appointment.start_time >= start_utc,
                Appointment.start_time < end_utc,
            )
        )
        return int(r.scalar_one())

    async def iter_for_reminders(
        self,
        window_start: datetime,
        window_end: datetime,
        reminder_field: str,
    ) -> list[Appointment]:
        col = getattr(Appointment, reminder_field)
        r = await self._session.execute(
            select(Appointment)
            .options(
                selectinload(Appointment.client),
                selectinload(Appointment.service),
                selectinload(Appointment.master),
            )
            .where(
                Appointment.status == AppointmentStatus.BOOKED,
                Appointment.start_time >= window_start,
                Appointment.start_time < window_end,
                col.is_(None),
            )
        )
        return list(r.scalars().unique().all())

    async def list_for_master_range(
        self,
        master_id: int,
        start_utc: datetime,
        end_utc: datetime,
        *,
        status: str | None = None,
    ) -> list[Appointment]:
        q = (
            select(Appointment)
            .options(
                selectinload(Appointment.client),
                selectinload(Appointment.service),
            )
            .where(
                Appointment.master_id == master_id,
                Appointment.start_time >= start_utc,
                Appointment.start_time < end_utc,
            )
            .order_by(Appointment.start_time)
        )
        if status:
            q = q.where(Appointment.status == status)
        r = await self._session.execute(q)
        return list(r.scalars().unique().all())

    async def count_booked_for_service(self, service_id: int, master_id: int) -> int:
        r = await self._session.execute(
            select(func.count())
            .select_from(Appointment)
            .where(
                Appointment.service_id == service_id,
                Appointment.master_id == master_id,
                Appointment.status == AppointmentStatus.BOOKED,
            )
        )
        return int(r.scalar() or 0)

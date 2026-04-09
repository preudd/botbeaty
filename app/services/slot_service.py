import datetime as dt
import logging
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Master, Service
from app.repositories.appointment_repo import AppointmentRepository
from app.repositories.schedule_repo import ScheduleRepository
from app.utils.timeutils import add_minutes, combine_local, utc_now

log = logging.getLogger(__name__)


@dataclass
class SlotService:
    session: AsyncSession

    def _day_bounds_utc(self, local_day: dt.date, tz_name: str) -> tuple[dt.datetime, dt.datetime]:
        tz = ZoneInfo(tz_name)
        start_local = dt.datetime.combine(local_day, dt.time.min, tzinfo=tz)
        end_local = start_local + dt.timedelta(days=1)
        return start_local.astimezone(ZoneInfo("UTC")), end_local.astimezone(ZoneInfo("UTC"))

    async def available_starts_utc(
        self,
        master: Master,
        service: Service,
        local_day: dt.date,
    ) -> list[dt.datetime]:
        tz_name = master.timezone or settings.default_master_timezone
        day_start_utc, day_end_utc = self._day_bounds_utc(local_day, tz_name)

        dow = local_day.weekday()
        sched_repo = ScheduleRepository(self.session)
        appt_repo = AppointmentRepository(self.session)

        schedule_rows = await sched_repo.list_for_master_day(master.id, dow)
        if not schedule_rows:
            return []

        busy = await appt_repo.list_booked_overlapping_interval(
            master.id, day_start_utc, day_end_utc
        )
        buffer = settings.slot_buffer_minutes
        busy_intervals = [
            (a.start_time, add_minutes(a.end_time, buffer))
            for a in busy
        ]

        duration = service.duration_minutes
        step = settings.slot_step_minutes
        slots: list[dt.datetime] = []

        for row in schedule_rows:
            work_start_local = combine_local(local_day, row.start_time, tz_name)
            work_end_local = combine_local(local_day, row.end_time, tz_name)
            work_start_utc = work_start_local.astimezone(ZoneInfo("UTC"))
            work_end_utc = work_end_local.astimezone(ZoneInfo("UTC"))

            cursor = work_start_utc
            now = utc_now()
            while True:
                slot_end = add_minutes(cursor, duration)
                slot_end_buffered = add_minutes(slot_end, buffer)
                if slot_end_buffered > work_end_utc:
                    break
                if cursor < now:
                    cursor = add_minutes(cursor, step)
                    continue
                if not self._overlaps_any(cursor, slot_end_buffered, busy_intervals):
                    slots.append(cursor)
                cursor = add_minutes(cursor, step)

        slots.sort()
        return slots

    async def is_start_bookable(
        self,
        master: Master,
        service: Service,
        start_utc: dt.datetime,
    ) -> bool:
        """True if this exact start is still among computed free slots for that local day."""
        if start_utc.tzinfo is None:
            raise ValueError("start_must_be_tz_aware")
        tz_name = master.timezone or settings.default_master_timezone
        local = start_utc.astimezone(ZoneInfo(tz_name))
        day = local.date()
        starts = await self.available_starts_utc(master, service, day)
        return any(abs((s - start_utc).total_seconds()) < 1.5 for s in starts)

    @staticmethod
    def _overlaps_any(
        start: dt.datetime,
        end: dt.datetime,
        intervals: list[tuple[dt.datetime, dt.datetime]],
    ) -> bool:
        for bs, be in intervals:
            if start < be and end > bs:
                return True
        return False

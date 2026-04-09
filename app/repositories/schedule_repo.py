import datetime as dt

from sqlalchemy import delete as sa_delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Schedule


class ScheduleRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_master_day(self, master_id: int, day_of_week: int) -> list[Schedule]:
        r = await self._session.execute(
            select(Schedule)
            .where(Schedule.master_id == master_id, Schedule.day_of_week == day_of_week)
            .order_by(Schedule.start_time)
        )
        return list(r.scalars().all())

    async def list_all_for_master(self, master_id: int) -> list[Schedule]:
        r = await self._session.execute(
            select(Schedule)
            .where(Schedule.master_id == master_id)
            .order_by(Schedule.day_of_week, Schedule.start_time)
        )
        return list(r.scalars().all())

    async def upsert_day(
        self, master_id: int, dow: int, start: dt.time, end: dt.time
    ) -> None:
        await self._session.execute(
            sa_delete(Schedule).where(
                Schedule.master_id == master_id,
                Schedule.day_of_week == dow,
            )
        )
        self._session.add(
            Schedule(master_id=master_id, day_of_week=dow, start_time=start, end_time=end)
        )
        await self._session.flush()

    async def delete_day(self, master_id: int, dow: int) -> None:
        await self._session.execute(
            sa_delete(Schedule).where(
                Schedule.master_id == master_id,
                Schedule.day_of_week == dow,
            )
        )
        await self._session.flush()

    async def replace_master_schedules(
        self, master_id: int, rows: list[tuple[int, dt.time, dt.time]]
    ) -> None:
        await self._session.execute(sa_delete(Schedule).where(Schedule.master_id == master_id))
        for dow, st, et in rows:
            self._session.add(
                Schedule(master_id=master_id, day_of_week=dow, start_time=st, end_time=et)
            )

    async def add_default_week(self, master_id: int) -> None:
        default = [
            (0, dt.time(10, 0), dt.time(19, 0)),
            (1, dt.time(10, 0), dt.time(19, 0)),
            (2, dt.time(10, 0), dt.time(19, 0)),
            (3, dt.time(10, 0), dt.time(19, 0)),
            (4, dt.time(10, 0), dt.time(19, 0)),
            (5, dt.time(10, 0), dt.time(17, 0)),
        ]
        for dow, st, et in default:
            self._session.add(
                Schedule(master_id=master_id, day_of_week=dow, start_time=st, end_time=et)
            )

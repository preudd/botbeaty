import datetime as dt
import logging

from aiogram import F, Router
from aiogram.types import CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.schedule import (
    schedule_day_kb,
    schedule_day_text,
    schedule_week_kb,
    schedule_week_text,
)
from app.repositories.master_repo import MasterRepository
from app.repositories.schedule_repo import ScheduleRepository
from app.utils.callback import parse_int

log = logging.getLogger(__name__)

router = Router(name="master_schedule")


async def _master(session: AsyncSession, tg_id: int):
    return await MasterRepository(session).get_by_telegram_id(tg_id)


@router.callback_query(F.data == "wiz:sched")
async def enter_schedule(q: CallbackQuery, session: AsyncSession, role: str) -> None:
    """Entry from Настройки → График работы."""
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    repo = ScheduleRepository(session)
    schedules = await repo.list_all_for_master(m.id)
    await q.message.edit_text(
        schedule_week_text(schedules),
        reply_markup=schedule_week_kb(schedules),
    )
    await q.answer()


@router.callback_query(F.data == "sch:week")
async def show_week(q: CallbackQuery, session: AsyncSession, role: str) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    repo = ScheduleRepository(session)
    schedules = await repo.list_all_for_master(m.id)
    await q.message.edit_text(
        schedule_week_text(schedules),
        reply_markup=schedule_week_kb(schedules),
    )
    await q.answer()


@router.callback_query(F.data.startswith("sch:day:"))
async def show_day(q: CallbackQuery, session: AsyncSession, role: str) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    dow = parse_int(q, 2)
    if dow is None:
        await q.answer("Ошибка", show_alert=True)
        return
    repo = ScheduleRepository(session)
    rows = await repo.list_for_master_day(m.id, dow)
    sched = rows[0] if rows else None
    await q.message.edit_text(
        schedule_day_text(dow, sched),
        reply_markup=schedule_day_kb(dow, sched),
    )
    await q.answer()


@router.callback_query(F.data.startswith("sch:off:"))
async def day_off(q: CallbackQuery, session: AsyncSession, role: str) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    dow = parse_int(q, 2)
    if dow is None:
        await q.answer("Ошибка", show_alert=True)
        return
    repo = ScheduleRepository(session)
    await repo.delete_day(m.id, dow)
    await q.message.edit_text(
        schedule_day_text(dow, None),
        reply_markup=schedule_day_kb(dow, None),
    )
    await q.answer("Выходной установлен")


@router.callback_query(F.data.startswith("sch:on:"))
async def day_on(q: CallbackQuery, session: AsyncSession, role: str) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    dow = parse_int(q, 2)
    if dow is None:
        await q.answer("Ошибка", show_alert=True)
        return
    repo = ScheduleRepository(session)
    await repo.upsert_day(m.id, dow, dt.time(10, 0), dt.time(19, 0))
    rows = await repo.list_for_master_day(m.id, dow)
    sched = rows[0] if rows else None
    await q.message.edit_text(
        schedule_day_text(dow, sched),
        reply_markup=schedule_day_kb(dow, sched),
    )
    await q.answer("Рабочий день включён")


@router.callback_query(F.data.startswith("sch:sh:"))
async def set_start(q: CallbackQuery, session: AsyncSession, role: str) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    parts = q.data.split(":")
    dow, hour, minute = int(parts[2]), int(parts[3]), int(parts[4])
    new_start = dt.time(hour, minute)

    repo = ScheduleRepository(session)
    rows = await repo.list_for_master_day(m.id, dow)
    if not rows:
        await q.answer("Сначала включите рабочий день", show_alert=True)
        return
    current = rows[0]
    if new_start >= current.end_time:
        await q.answer("Начало должно быть раньше конца смены", show_alert=True)
        return

    await repo.upsert_day(m.id, dow, new_start, current.end_time)
    rows = await repo.list_for_master_day(m.id, dow)
    sched = rows[0] if rows else None
    await q.message.edit_text(
        schedule_day_text(dow, sched),
        reply_markup=schedule_day_kb(dow, sched),
    )
    await q.answer("Сохранено")


@router.callback_query(F.data.startswith("sch:eh:"))
async def set_end(q: CallbackQuery, session: AsyncSession, role: str) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await _master(session, q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return
    parts = q.data.split(":")
    dow, hour, minute = int(parts[2]), int(parts[3]), int(parts[4])
    new_end = dt.time(hour, minute)

    repo = ScheduleRepository(session)
    rows = await repo.list_for_master_day(m.id, dow)
    if not rows:
        await q.answer("Сначала включите рабочий день", show_alert=True)
        return
    current = rows[0]
    if new_end <= current.start_time:
        await q.answer("Конец должен быть позже начала смены", show_alert=True)
        return

    await repo.upsert_day(m.id, dow, current.start_time, new_end)
    rows = await repo.list_for_master_day(m.id, dow)
    sched = rows[0] if rows else None
    await q.message.edit_text(
        schedule_day_text(dow, sched),
        reply_markup=schedule_day_kb(dow, sched),
    )
    await q.answer("Сохранено")

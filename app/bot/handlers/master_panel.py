import csv
import datetime as dt
import io
import logging
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.inline import (
    master_appointment_actions,
    master_appointments_filter_kb,
    master_export_period_kb,
)
from app.core.config import settings
from app.core.constants import PlanType
from app.models.service import Service
from app.repositories.appointment_repo import AppointmentRepository
from app.repositories.master_repo import MasterRepository
from app.services.booking_service import BookingService
from app.services.chat_proxy_service import ChatProxyService
from app.services.master_menu import master_reply_kb
from app.services.notification_service import NotificationService
from app.services.subscription_service import SubscriptionService
from app.services.subscription_plans import get_plan
from app.services.yookassa_service import YooKassaService
from app.utils.callback import parse_int
from app.utils.money import format_money_rub
from app.utils.timeutils import to_utc

log = logging.getLogger(__name__)

router = Router(name="master_panel")


class PickDateStates(StatesGroup):
    waiting_date = State()


class CancelApptStates(StatesGroup):
    waiting_reason = State()


def _master_local_today(master_tz: str) -> dt.date:
    return dt.datetime.now(tz=ZoneInfo(master_tz)).date()


@router.message(Command("addservice"))
async def master_add_service(message: Message, session: AsyncSession, role: str) -> None:
    from decimal import Decimal

    if role != "master":
        await message.answer("У вас нет доступа.")
        return
    mrepo = MasterRepository(session)
    m = await mrepo.get_by_telegram_id(message.from_user.id)
    if not m:
        await message.answer("Только для мастера.")
        return
    parts = (message.text or "").split()
    if len(parts) < 4:
        await message.answer(
            "Формат: /addservice Название минуты цена\n"
            "То же самое удобнее в меню: «Профиль и услуги»."
        )
        return
    name = " ".join(parts[1:-2])
    minutes_raw = parts[-2]
    price_raw = parts[-1]
    try:
        minutes = int(minutes_raw)
        price = Decimal(price_raw)
    except Exception:
        await message.answer("Минуты и цена — числа.")
        return
    session.add(Service(master_id=m.id, name=name, duration_minutes=minutes, price=price))
    await message.answer("Услуга добавлена. Список и цены: «Профиль и услуги».")


@router.message(F.text == "Мои записи")
async def master_my_appointments_entry(message: Message, session: AsyncSession, role: str) -> None:
    if role != "master":
        await message.answer("У вас нет доступа.")
        return
    mrepo = MasterRepository(session)
    m = await mrepo.get_by_telegram_id(message.from_user.id)
    if not m:
        await message.answer("Вы не мастер.")
        return
    await message.answer("Период:", reply_markup=master_appointments_filter_kb())


@router.callback_query(F.data.startswith("mw:"))
async def master_appointments_window(
    q: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
    role: str,
) -> None:
    if role != "master":
        await q.answer("У вас нет доступа", show_alert=True)
        return
    mrepo = MasterRepository(session)
    m = await mrepo.get_by_telegram_id(q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return

    tz = m.timezone or settings.default_master_timezone
    mode = q.data.split(":")[1]
    today = _master_local_today(tz)

    if mode == "today":
        target = today
    elif mode == "tomorrow":
        target = today + dt.timedelta(days=1)
    elif mode == "pick":
        await state.set_state(PickDateStates.waiting_date)
        await q.message.edit_text("Дата ДД.ММ.ГГГГ")
        await q.answer()
        return
    else:
        await q.answer()
        return

    await _send_appointment_list(q.message, session, m.id, target, tz)
    await q.answer()


@router.message(PickDateStates.waiting_date, F.text)
async def master_pick_date_text(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
    role: str,
) -> None:
    if role != "master":
        await state.clear()
        return
    mrepo = MasterRepository(session)
    m = await mrepo.get_by_telegram_id(message.from_user.id)
    if not m:
        await state.clear()
        return
    try:
        target = dt.datetime.strptime(message.text.strip(), "%d.%m.%Y").date()
    except ValueError:
        await message.answer("Формат: ДД.ММ.ГГГГ")
        return
    await state.clear()
    tz = m.timezone or settings.default_master_timezone
    await _send_appointment_list_message(message, session, m.id, target, tz)


async def _send_appointment_list_message(
    message: Message,
    session: AsyncSession,
    master_id: int,
    local_day: dt.date,
    master_tz: str,
) -> None:
    from app.utils.timeutils import local_day_bounds_utc

    start_utc, end_utc = local_day_bounds_utc(local_day, master_tz)
    repo = AppointmentRepository(session)
    rows = await repo.list_for_master_on_date(master_id, start_utc, end_utc)
    if not rows:
        await message.answer("Нет записей")
        return
    lines = []
    for a in rows:
        t = a.start_time.astimezone(ZoneInfo(master_tz)).strftime("%H:%M")
        cname = (a.client.name or "Клиент") if a.client else "Клиент"
        cph = getattr(a.client, "phone", None) if a.client else None
        cusr = getattr(a.client, "username", None) if a.client else None
        sname = a.service.name if a.service else "Услуга"
        parts = [p for p in [cph, f"@{cusr}" if cusr else None] if p]
        tail = f", {' · '.join(parts)}" if parts else ""
        lines.append(f"{t} — {sname} — {cname}{tail} (id{a.id})")
    await message.answer("\n".join(lines))


async def _send_appointment_list(
    message: Message,
    session: AsyncSession,
    master_id: int,
    local_day: dt.date,
    master_tz: str,
) -> None:
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    from app.utils.timeutils import local_day_bounds_utc

    start_utc, end_utc = local_day_bounds_utc(local_day, master_tz)
    repo = AppointmentRepository(session)
    rows = await repo.list_for_master_on_date(master_id, start_utc, end_utc)
    if not rows:
        await message.edit_text("Нет записей")
        return
    lines = []
    buttons = []
    for a in rows:
        t = a.start_time.astimezone(ZoneInfo(master_tz)).strftime("%H:%M")
        cname = (a.client.name or "Клиент") if a.client else "Клиент"
        cph = getattr(a.client, "phone", None) if a.client else None
        cusr = getattr(a.client, "username", None) if a.client else None
        sname = a.service.name if a.service else "Услуга"
        parts = [p for p in [cph, f"@{cusr}" if cusr else None] if p]
        tail = f", {' · '.join(parts)}" if parts else ""
        lines.append(f"{t} — {sname} — {cname}{tail}")
        buttons.append([InlineKeyboardButton(text=f"{t} {sname}", callback_data=f"mp:{a.id}")])
    text = "\n".join(lines)[:3500]
    await message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons[:20]))


@router.callback_query(F.data.startswith("mp:"))
async def master_open_appt_cb(q: CallbackQuery, session: AsyncSession, role: str) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    mrepo = MasterRepository(session)
    m = await mrepo.get_by_telegram_id(q.from_user.id)
    if not m:
        await q.answer("Нет", show_alert=True)
        return
    appt_id = parse_int(q, 1)
    if appt_id is None:
        await q.answer("Ошибка", show_alert=True)
        return
    await _show_appt_card(q.message, session, m, appt_id)
    await q.answer()


@router.message(F.text.startswith("/ap_"))
async def master_open_appt_cmd(message: Message, session: AsyncSession, role: str) -> None:
    if role != "master":
        return
    mrepo = MasterRepository(session)
    m = await mrepo.get_by_telegram_id(message.from_user.id)
    if not m:
        return
    try:
        appt_id = int(message.text.replace("/ap_", "").strip())
    except ValueError:
        return
    await _show_appt_card(message, session, m, appt_id)


async def _show_appt_card(
    message: Message,
    session: AsyncSession,
    m,
    appt_id: int,
) -> None:
    repo = AppointmentRepository(session)
    appt = await repo.get_by_id_for_master(appt_id, m.id)
    if not appt:
        await message.answer("Не найдено.")
        return
    tz = m.timezone or settings.default_master_timezone
    t = appt.start_time.astimezone(ZoneInfo(tz)).strftime("%d.%m %H:%M")
    cname = appt.client.name or "Клиент"
    cph = getattr(appt.client, "phone", None) or ""
    cusr = getattr(appt.client, "username", None) or ""
    text = f"{t}\n{appt.service.name}\n{cname}"
    if cph:
        text += f"\n📞 {cph}"
    if cusr:
        text += f"\n💬 @{cusr}"
    await message.answer(text, reply_markup=master_appointment_actions(appt.id))


@router.callback_query(F.data.startswith("ma:chat:"))
async def master_chat_client(
    q: CallbackQuery,
    session: AsyncSession,
    chat_proxy: ChatProxyService,
    role: str,
) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    mrepo = MasterRepository(session)
    m = await mrepo.get_by_telegram_id(q.from_user.id)
    if not m:
        await q.answer("Нет", show_alert=True)
        return
    aid = parse_int(q, 2)
    if aid is None:
        await q.answer("Ошибка", show_alert=True)
        return
    repo = AppointmentRepository(session)
    appt = await repo.get_by_id_for_master(aid, m.id)
    if not appt or not appt.client:
        await q.answer("Нет клиента", show_alert=True)
        return
    from app.services.messenger import client_external_id
    from app.core.constants import Channel

    client_tg = client_external_id(appt.client, Channel.TELEGRAM)
    if client_tg is None or m.telegram_id is None:
        await q.answer("Чат доступен только для клиентов Telegram", show_alert=True)
        return
    await chat_proxy.bind(m.telegram_id, client_tg)
    await q.message.answer("Пишите сообщения — уйдут клиенту. /cancel_chat — выход.")
    svc_name = appt.service.name if appt.service else "услуга"
    await q.bot.send_message(
        client_tg,
        f"💬 Мастер {m.name} начал диалог с вами (по записи «{svc_name}»).\n\n"
        "Просто напишите ответ — мастер его получит.\n"
        "Чтобы завершить диалог — отправьте /cancel_chat",
    )
    await q.answer()


@router.callback_query(F.data.startswith("ma:cx:"))
async def master_cancel_appt(
    q: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
    role: str,
) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    mrepo = MasterRepository(session)
    m = await mrepo.get_by_telegram_id(q.from_user.id)
    if not m:
        await q.answer("Нет", show_alert=True)
        return
    aid = parse_int(q, 2)
    if aid is None:
        await q.answer("Ошибка", show_alert=True)
        return
    repo = AppointmentRepository(session)
    appt = await repo.get_by_id_for_master(aid, m.id)
    if not appt:
        await q.answer("Не найдено", show_alert=True)
        return
    await state.set_state(CancelApptStates.waiting_reason)
    await state.update_data(cancel_appt_id=aid)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Отменить без комментария", callback_data="ma:cx_skip")],
    ])
    await q.message.edit_text(
        "Напишите причину отмены (клиент увидит её в уведомлении).\n\n"
        "Или нажмите кнопку ниже, чтобы отменить без комментария.",
        reply_markup=kb,
    )
    await q.answer()


@router.callback_query(CancelApptStates.waiting_reason, F.data == "ma:cx_skip")
async def master_cancel_skip_reason(
    q: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
    role: str,
) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    data = await state.get_data()
    aid = data.get("cancel_appt_id")
    if not aid:
        await state.clear()
        await q.answer("Сессия устарела", show_alert=True)
        return
    mrepo = MasterRepository(session)
    m = await mrepo.get_by_telegram_id(q.from_user.id)
    if not m:
        await state.clear()
        await q.answer("Нет", show_alert=True)
        return
    repo = AppointmentRepository(session)
    appt = await repo.get_by_id_for_master(aid, m.id)
    if not appt:
        await state.clear()
        await q.answer("Не найдено", show_alert=True)
        return
    book = BookingService(session, q.bot)
    await book.cancel_appointment(appt)
    await state.clear()
    await q.message.edit_text("Запись отменена.")
    await q.answer()


@router.message(CancelApptStates.waiting_reason, F.text)
async def master_cancel_with_reason(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
    role: str,
) -> None:
    if role != "master":
        await state.clear()
        return
    data = await state.get_data()
    aid = data.get("cancel_appt_id")
    if not aid:
        await state.clear()
        await message.answer("Сессия устарела.")
        return
    reason = (message.text or "").strip()[:500]
    mrepo = MasterRepository(session)
    m = await mrepo.get_by_telegram_id(message.from_user.id)
    if not m:
        await state.clear()
        return
    repo = AppointmentRepository(session)
    appt = await repo.get_by_id_for_master(aid, m.id)
    if not appt:
        await state.clear()
        await message.answer("Запись не найдена.")
        return
    book = BookingService(session, message.bot)
    await book.cancel_appointment(appt, reason=reason)
    await state.clear()
    await message.answer("Запись отменена.")


_STATUS_RU = {"booked": "Активна", "cancelled": "Отменена", "completed": "Завершена"}
_EXPORT_WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def _period_bounds(
    mode: str, tz: ZoneInfo,
) -> tuple[dt.datetime, dt.datetime, str]:
    """Return (start_utc, end_utc, human_label) for the chosen period."""
    now_local = dt.datetime.now(tz=tz)
    today = now_local.date()

    if mode == "today":
        s = dt.datetime.combine(today, dt.time.min, tzinfo=tz)
        e = s + dt.timedelta(days=1)
        return s.astimezone(ZoneInfo("UTC")), e.astimezone(ZoneInfo("UTC")), f"Сегодня ({today.strftime('%d.%m.%Y')})"
    if mode == "tomorrow":
        d = today + dt.timedelta(days=1)
        s = dt.datetime.combine(d, dt.time.min, tzinfo=tz)
        e = s + dt.timedelta(days=1)
        return s.astimezone(ZoneInfo("UTC")), e.astimezone(ZoneInfo("UTC")), f"Завтра ({d.strftime('%d.%m.%Y')})"
    if mode == "week":
        mon = today - dt.timedelta(days=today.weekday())
        sun = mon + dt.timedelta(days=7)
        s = dt.datetime.combine(mon, dt.time.min, tzinfo=tz)
        e = dt.datetime.combine(sun, dt.time.min, tzinfo=tz)
        return s.astimezone(ZoneInfo("UTC")), e.astimezone(ZoneInfo("UTC")), f"Неделя {mon.strftime('%d.%m')}–{(sun - dt.timedelta(days=1)).strftime('%d.%m')}"
    if mode == "month":
        first = today.replace(day=1)
        if today.month == 12:
            nxt = first.replace(year=today.year + 1, month=1)
        else:
            nxt = first.replace(month=today.month + 1)
        s = dt.datetime.combine(first, dt.time.min, tzinfo=tz)
        e = dt.datetime.combine(nxt, dt.time.min, tzinfo=tz)
        return s.astimezone(ZoneInfo("UTC")), e.astimezone(ZoneInfo("UTC")), f"Месяц ({first.strftime('%m.%Y')})"
    if mode == "past30":
        d30 = today - dt.timedelta(days=30)
        s = dt.datetime.combine(d30, dt.time.min, tzinfo=tz)
        e = dt.datetime.combine(today + dt.timedelta(days=1), dt.time.min, tzinfo=tz)
        return s.astimezone(ZoneInfo("UTC")), e.astimezone(ZoneInfo("UTC")), "Последние 30 дней"
    s = dt.datetime(2020, 1, 1, tzinfo=tz)
    e = dt.datetime.combine(today + dt.timedelta(days=1), dt.time.min, tzinfo=tz)
    return s.astimezone(ZoneInfo("UTC")), e.astimezone(ZoneInfo("UTC")), "Все записи"


def _build_csv_bytes(rows, tz: ZoneInfo) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, dialect="excel", delimiter=";")
    writer.writerow(["Дата", "День", "Время", "Услуга", "Мин", "Цена ₽", "Клиент", "Username", "Телефон", "Статус"])
    for a in rows:
        local = a.start_time.astimezone(tz)
        wd = _EXPORT_WEEKDAYS[local.weekday()]
        svc = a.service.name if a.service else "—"
        dur = str(a.service.duration_minutes) if a.service else ""
        price = str(a.service.price) if a.service else ""
        cname = (a.client.name or "—") if a.client else "—"
        cusr = (getattr(a.client, "username", None) or "") if a.client else ""
        if cusr:
            cusr = f"@{cusr}"
        cphone = (getattr(a.client, "phone", None) or "—") if a.client else "—"
        status = _STATUS_RU.get(a.status, a.status)
        writer.writerow([
            local.strftime("%d.%m.%Y"),
            wd,
            local.strftime("%H:%M"),
            svc,
            dur,
            price,
            cname,
            cusr,
            cphone,
            status,
        ])
    return buf.getvalue().encode("utf-8-sig")


def _build_summary_text(rows, tz: ZoneInfo, label: str) -> str:
    booked = [a for a in rows if a.status == "booked"]
    cancelled = [a for a in rows if a.status == "cancelled"]
    total_revenue = sum(
        (a.service.price if a.service else 0) for a in booked
    )
    lines = [
        f"📊 Выгрузка: {label}",
        "",
        f"Всего записей: {len(rows)}",
        f"  Активных: {len(booked)}",
        f"  Отменённых: {len(cancelled)}",
        f"Сумма (активные): {total_revenue} ₽",
        "",
    ]
    if booked:
        lines.append("Ближайшие / последние записи:")
        for a in booked[:10]:
            local = a.start_time.astimezone(tz)
            cname = (a.client.name or "Клиент") if a.client else "Клиент"
            svc = a.service.name if a.service else "Услуга"
            lines.append(
                f"  {local.strftime('%d.%m %H:%M')} — {svc} — {cname}"
            )
        if len(booked) > 10:
            lines.append(f"  …и ещё {len(booked) - 10}")
    else:
        lines.append("Записей за этот период нет.")
    lines.append("\nПолная таблица — в файле ⬇️")
    return "\n".join(lines)


@router.message(F.text == "📊 Выгрузка")
async def master_export_entry(message: Message, session: AsyncSession, role: str) -> None:
    if role != "master":
        await message.answer("У вас нет доступа.")
        return
    m = await MasterRepository(session).get_by_telegram_id(message.from_user.id)
    if not m:
        await message.answer("Вы не мастер.")
        return
    await message.answer(
        "📊 Выгрузка записей\n\nВыберите период:",
        reply_markup=master_export_period_kb(),
    )


@router.callback_query(F.data.startswith("ma:exp:"))
async def master_export_generate(
    q: CallbackQuery,
    session: AsyncSession,
    role: str,
) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    m = await MasterRepository(session).get_by_telegram_id(q.from_user.id)
    if not m:
        await q.answer("Нет доступа", show_alert=True)
        return

    mode = q.data.split(":")[2]
    tz_name = m.timezone or settings.default_master_timezone
    tz = ZoneInfo(tz_name)
    start_utc, end_utc, label = _period_bounds(mode, tz)

    repo = AppointmentRepository(session)
    rows = await repo.list_for_master_range(m.id, start_utc, end_utc)

    summary = _build_summary_text(rows, tz, label)
    await q.message.edit_text(summary)

    if rows:
        csv_bytes = _build_csv_bytes(rows, tz)
        fname = f"appointments_{mode}_{dt.date.today().isoformat()}.csv"
        doc = BufferedInputFile(csv_bytes, filename=fname)
        await q.message.answer_document(doc, caption="📎 Таблица записей (CSV, открывается в Excel)")
    await q.answer()


@router.message(F.text == "Подписка")
async def master_subscription(message: Message, session: AsyncSession, role: str) -> None:
    if role != "master":
        await message.answer("У вас нет доступа.")
        return
    mrepo = MasterRepository(session)
    m = await mrepo.get_by_telegram_id(message.from_user.id)
    if not m:
        await message.answer("Вы не мастер.")
        return
    sub = await SubscriptionService(session).get_effective(m.id)
    if not sub:
        await message.answer("Нет данных подписки.")
        return
    plan = get_plan(sub.plan_type)
    sub_svc = SubscriptionService(session)
    ok = sub_svc.allows_booking(sub)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text="Оплатить подписку" if not ok else "Продлить",
                callback_data="sub:pay",
            )],
        ]
    )
    exp = to_utc(sub.expires_at).astimezone(ZoneInfo(settings.timezone)).strftime("%d.%m.%Y %H:%M")
    status = "активна" if ok else "истекла"
    extend_days = settings.subscription_extend_days
    p_solo = get_plan(PlanType.SOLO.value)
    p_salon = get_plan(PlanType.SMALL_SALON.value)
    await message.answer(
        f"💳 Подписка\n"
        f"Текущий тариф: {plan.title}\n"
        f"Подписка: {status}\n"
        f"До: {exp}\n\n"
        f"Стоимость продления ({extend_days} дн.):\n"
        f"• Соло (один мастер) — {format_money_rub(p_solo.price_rub)} ₽\n"
        f"• Салон — {format_money_rub(p_salon.price_rub)} ₽\n\n"
        f"После оплаты срок продлевается на {extend_days} календарных дней "
        f"(не календарный месяц).",
        reply_markup=kb,
    )


@router.callback_query(F.data == "sub:pay")
async def master_pay_sub(q: CallbackQuery, session: AsyncSession, role: str) -> None:
    if role != "master":
        await q.answer("Нет доступа", show_alert=True)
        return
    mrepo = MasterRepository(session)
    m = await mrepo.get_by_telegram_id(q.from_user.id)
    if not m:
        await q.answer("Нет", show_alert=True)
        return
    yk = YooKassaService()
    if not yk.is_configured():
        await q.answer("Оплата не настроена", show_alert=True)
        return
    sub = await SubscriptionService(session).get_effective(m.id)
    plan_type = sub.plan_type if sub else "solo"
    try:
        url, _pid = yk.create_subscription_payment(m.id, m.salon_id, plan_type)
    except Exception:
        log.exception("yookassa_create_failed")
        await q.answer("Ошибка создания платежа", show_alert=True)
        return
    await q.message.answer(
        f"Оплата: {url}\n\n"
        "После оплаты вернитесь в этот чат. Если подписка не обновилась сразу — "
        "подождите минуту или откройте меню мастера командой /master.",
    )
    await q.answer()


@router.message(Command("debug_pay"))
async def debug_pay_command(message: Message, session: AsyncSession, role: str) -> None:
    """Simulate a successful payment (LOCAL_DEV + admin only)."""
    if not settings.local_dev:
        return
    if settings.admin_telegram_id and message.from_user.id != settings.admin_telegram_id:
        return
    if role != "master":
        await message.answer("Только для мастера.")
        return
    mrepo = MasterRepository(session)
    m = await mrepo.get_by_telegram_id(message.from_user.id)
    if not m:
        await message.answer("Вы не мастер.")
        return
    sub = await SubscriptionService(session).get_effective(m.id)
    plan_type = sub.plan_type if sub else "solo"
    plan = get_plan(plan_type)
    await SubscriptionService(session).extend_paid(m.id, plan_type)
    new_sub = await SubscriptionService(session).get_effective(m.id)
    if not new_sub:
        await message.answer("Ошибка: подписка не обновилась.")
        return
    await NotificationService(message.bot).notify_master_subscription_paid(
        master=m,
        plan_title=plan.title,
        expires_at=new_sub.expires_at,
        amount_rub=format_money_rub(plan.price_rub),
    )
    kb = await master_reply_kb(session, m)
    await message.answer("Меню мастера восстановлено.", reply_markup=kb)

from __future__ import annotations

import datetime as dt
import json
import logging
from decimal import Decimal
from typing import Any

from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.inline import (
    booking_comment_skip_kb,
    client_goto_services_kb,
    client_pdn_consent_kb,
    confirm_keyboard,
    dates_keyboard,
    services_keyboard,
    slots_keyboard,
)
from app.bot.keyboards.onboarding import REPLY_REMOVE, phone_request_kb
from app.bot.states.booking import BookingStates
from app.utils.callback import parse_int
from app.core.config import settings
from app.core.legal_copy import MSG_NEED_PDN_CONSENT, consent_gate_text, meta_footer_block
from app.models import Master, Salon, Service
from app.repositories.master_repo import MasterRepository
from app.repositories.salon_repo import SalonRepository
from app.repositories.service_repo import ServiceRepository
from app.services.booking_service import BookingService
from app.services.client_privacy import client_has_pdn_consent, load_client, record_pdn_consent
from app.services.slot_service import SlotService
from app.services.subscription_service import SubscriptionService

log = logging.getLogger(__name__)

router = Router(name="client_booking")


async def _guard_pdn_message(message: Message, session: AsyncSession) -> bool:
    cl = await load_client(session, message.from_user.id)
    if client_has_pdn_consent(cl):
        return True
    await message.answer(MSG_NEED_PDN_CONSENT)
    return False


async def _guard_pdn_callback(q: CallbackQuery, session: AsyncSession) -> bool:
    cl = await load_client(session, q.from_user.id)
    if client_has_pdn_consent(cl):
        return True
    await q.answer(
        "Сначала примите согласие на обработку персональных данных.",
        show_alert=True,
    )
    return False

_CAPTION_MAX = 1024
_TEXT_MAX = 4096
_BOOKING_NOTE_MAX = 500


def _format_price_rub(amount: Decimal) -> str:
    q = amount.quantize(Decimal("0.01"))
    if q == q.to_integral_value():
        return str(int(q))
    return str(q)


def build_client_intro_text(master: Master) -> str:
    """Приветствие без списка услуг (шаг 1)."""
    custom = (master.client_welcome_text or "").strip()
    if custom:
        return custom
    rows = [
        "Здравствуйте!",
        "",
        f"Вы записываетесь к мастеру: {master.name}",
    ]
    if master.username:
        rows.append(f"Контакт в Telegram: @{master.username}")
    rows.extend(
        [
            "",
            "Когда будете готовы — нажмите кнопку ниже, чтобы перейти к выбору услуги.",
        ]
    )
    return "\n".join(rows)


def build_client_services_text(services: list[Service]) -> str:
    """Список услуг (шаг 2)."""
    rows = ["Доступные услуги:", ""]
    for s in services:
        price = _format_price_rub(s.price)
        rows.append(f"• {s.name} — {s.duration_minutes} мин, {price} ₽")
    rows.extend(
        [
            "",
            "Ниже выберите услугу кнопкой.",
        ]
    )
    return "\n".join(rows)


def _truncate(s: str, max_len: int) -> str:
    if len(s) <= max_len:
        return s
    return s[: max_len - 1] + "…"


def _booking_confirm_text(
    *,
    master: Master,
    service: Service,
    local: dt.datetime,
    client_name: str,
    client_phone: str,
    client_note: str | None = None,
) -> str:
    price = _format_price_rub(service.price)
    note_block = ""
    if client_note:
        preview = client_note if len(client_note) <= 400 else client_note[:397] + "…"
        note_block = f"\n• Комментарий мастеру: {preview}\n"
    return (
        "Проверьте запись:\n"
        f"• Ваше имя: {client_name}\n"
        f"• Телефон: {client_phone}\n"
        f"• Услуга: {service.name} ({service.duration_minutes} мин, {price} ₽)\n"
        f"• Дата и время: {local.strftime('%d.%m %H:%M')}\n"
        f"• Мастер: {master.name}"
        f"{note_block}\n\n"
        "Подтверждаете?\n\n"
        "Если свободное время изменилось — нажмите «Обновить слоты»."
    )


_WEEKDAYS_RU = (
    "понедельник",
    "вторник",
    "среда",
    "четверг",
    "пятница",
    "суббота",
    "воскресенье",
)


async def _safe_delete(msg: Message) -> None:
    try:
        await msg.delete()
    except Exception:
        pass


def build_booking_success_text(
    *,
    master: Master,
    service: Service,
    local_start: dt.datetime,
    salon: Salon | None,
    client_name: str | None = None,
    client_phone: str | None = None,
    client_note: str | None = None,
) -> str:
    """Сообщение клиенту после успешной записи."""
    price = _format_price_rub(service.price)
    wd = _WEEKDAYS_RU[local_start.weekday()]
    cn = client_name or "—"
    cp = client_phone or "—"
    lines: list[str] = [
        "✅ Запись создана",
        "",
        "Ваши данные в записи",
        f"• Имя: {cn}",
        f"• Телефон: {cp}",
        "",
        "Что записано",
        f"• Услуга: {service.name}",
        f"• Длительность: {service.duration_minutes} мин",
        f"• Стоимость: {price} ₽",
        "",
        "Когда и где",
        f"• Дата и время: {wd}, {local_start.strftime('%d.%m.%Y в %H:%M')}",
        f"• Мастер: {master.name}",
    ]
    if master.username:
        lines.append(f"• Telegram мастера: @{master.username}")

    if salon:
        if salon.name and salon.name.strip() and salon.name != master.name:
            lines.append(f"• Студия / салон: {salon.name}")
        parts: list[str] = []
        if salon.city:
            parts.append(salon.city.strip())
        if salon.address:
            parts.append(salon.address.strip())
        if parts:
            lines.append(f"• Адрес: {', '.join(parts)}")
        if getattr(salon, "is_online", False):
            lines.append("• Формат: онлайн")

    contacts: list[str] = []
    show_meta_footer = bool(master.instagram or master.whatsapp)
    if master.phone:
        contacts.append(f"Телефон: {master.phone}")
    if master.instagram:
        contacts.append(f"Instagram: {master.instagram}")
    if master.vk:
        contacts.append(f"VK: {master.vk}")
    if master.whatsapp:
        contacts.append(f"WhatsApp: {master.whatsapp}")
    raw_cj = master.contacts_json
    if raw_cj:
        try:
            extra = json.loads(raw_cj)
            if isinstance(extra, dict):
                if extra.get("max"):
                    contacts.append(f"MAX: {extra['max']}")
                tg = extra.get("telegram")
                if tg and (not master.username):
                    contacts.append(f"Контакт: {tg}")
                if extra.get("instagram") or extra.get("whatsapp"):
                    show_meta_footer = True
        except (json.JSONDecodeError, TypeError):
            pass

    if client_note:
        lines.extend(["", "Комментарий для мастера", client_note[:_BOOKING_NOTE_MAX]])

    if contacts:
        lines.extend(["", "Связаться с мастером"])
        lines.extend(f"• {c}" for c in contacts)

    if show_meta_footer:
        lines.append(meta_footer_block())

    lines.extend(
        [
            "",
            "Мы напомним о визите в Telegram за день и за два часа до приёма.",
            "Если планы изменятся — предупредите мастера заранее.",
            "",
            "💡 Совет: ссылка на запись к этому мастеру есть под этим сообщением — "
            "так проще прийти повторно.",
        ]
    )
    return "\n".join(lines)


async def _send_client_booking_intro(
    bot: Bot,
    chat_id: int,
    session: AsyncSession,
    state: FSMContext,
    master: Master,
) -> None:
    """Экран приветствия после согласия ПДн (и для превью мастера)."""
    svc_repo = ServiceRepository(session)
    services = await svc_repo.list_for_master(master.id)
    if not services:
        await bot.send_message(chat_id, "У мастера нет услуг.")
        await state.clear()
        return

    intro = build_client_intro_text(master)
    kb = client_goto_services_kb()

    sent: Message
    if master.logo_file_id:
        try:
            sent = await bot.send_photo(
                chat_id,
                master.logo_file_id,
                caption=_truncate(intro, _CAPTION_MAX),
                reply_markup=kb,
            )
        except Exception:
            log.debug("logo_send_failed master_id=%s", master.id, exc_info=True)
            sent = await bot.send_message(chat_id, _truncate(intro, _TEXT_MAX), reply_markup=kb)
    else:
        sent = await bot.send_message(chat_id, _truncate(intro, _TEXT_MAX), reply_markup=kb)

    await state.set_state(BookingStates.client_welcome)
    await state.update_data(booking_intro_msg_id=sent.message_id)


async def _goto_booking_confirm(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    data = await state.get_data()
    master_id = data.get("master_id")
    service_id = data.get("service_id")
    ts = data.get("start_ts")
    ui_id = data.get("booking_ui_msg_id")
    name = data.get("booking_client_name")
    phone = data.get("booking_client_phone")
    note = data.get("booking_client_note")
    if not all([master_id, service_id, ts, ui_id, name, phone]):
        await state.clear()
        await message.answer("Сессия устарела. Откройте ссылку мастера снова.")
        return
    mrepo = MasterRepository(session)
    master = await mrepo.get_by_id(master_id)
    svc_repo = ServiceRepository(session)
    service = await svc_repo.get_by_id_for_master(service_id, master_id)
    if not master or not service:
        await state.clear()
        await message.answer("Ошибка. Откройте ссылку мастера снова.")
        return
    start_utc = dt.datetime.fromtimestamp(int(ts), tz=ZoneInfo("UTC"))
    tz = master.timezone or settings.default_master_timezone
    local = start_utc.astimezone(ZoneInfo(tz))
    await state.set_state(BookingStates.confirm)
    note_str = str(note).strip() if note else None
    await message.bot.edit_message_text(
        _booking_confirm_text(
            master=master,
            service=service,
            local=local,
            client_name=str(name),
            client_phone=str(phone),
            client_note=note_str or None,
        ),
        chat_id=message.chat.id,
        message_id=int(ui_id),
        reply_markup=confirm_keyboard(),
    )


async def start_booking_flow(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
    master: Master,
    *,
    skip_pdn_consent: bool = False,
) -> None:
    await state.update_data(master_id=master.id, slug=master.slug)
    svc_repo = ServiceRepository(session)
    services = await svc_repo.list_for_master(master.id)
    if not services:
        await message.answer("У мастера нет услуг.")
        await state.clear()
        return

    if not skip_pdn_consent:
        cl = await load_client(session, message.from_user.id)
        if not client_has_pdn_consent(cl):
            await state.set_state(BookingStates.client_consent)
            await message.answer(
                consent_gate_text(),
                reply_markup=client_pdn_consent_kb(),
            )
            return

    await _send_client_booking_intro(message.bot, message.chat.id, session, state, master)


@router.callback_query(BookingStates.client_consent, F.data == "bk:consent_yes")
async def client_pdn_consent_accept(
    q: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    await record_pdn_consent(session, q.from_user.id, username=q.from_user.username)
    data = await state.get_data()
    master_id = data.get("master_id")
    if not master_id:
        await q.answer("Сессия устарела", show_alert=True)
        return
    mrepo = MasterRepository(session)
    master = await mrepo.get_by_id(int(master_id))
    if not master:
        await state.clear()
        await q.answer("Ошибка", show_alert=True)
        return
    sub = await SubscriptionService(session).get_effective(int(master_id))
    if not SubscriptionService(session).allows_booking(sub):
        await state.clear()
        await q.answer("Запись закрыта", show_alert=True)
        return

    chat_id = q.message.chat.id
    try:
        await q.message.delete()
    except Exception:
        pass
    await q.answer()

    await _send_client_booking_intro(q.bot, chat_id, session, state, master)


@router.callback_query(BookingStates.client_welcome, F.data == "bk:services")
async def client_goto_services(
    q: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    if not await _guard_pdn_callback(q, session):
        return
    data = await state.get_data()
    master_id = data.get("master_id")
    if not master_id:
        await q.answer("Сессия устарела", show_alert=True)
        return

    svc_repo = ServiceRepository(session)
    services = await svc_repo.list_for_master(master_id)
    if not services:
        await q.answer("Нет услуг", show_alert=True)
        return

    mrepo = MasterRepository(session)
    master = await mrepo.get_by_id(master_id)
    if not master:
        await q.answer("Ошибка", show_alert=True)
        return

    sub = await SubscriptionService(session).get_effective(master_id)
    if not SubscriptionService(session).allows_booking(sub):
        await q.answer("Запись закрыта", show_alert=True)
        return

    text = build_client_services_text(services)
    kb = services_keyboard(services)

    try:
        if q.message.photo:
            if len(text) <= _CAPTION_MAX:
                await q.message.edit_caption(caption=text, reply_markup=kb)
            else:
                await q.message.edit_reply_markup(
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[]),
                )
                full = _truncate(text, _TEXT_MAX)
                await q.message.answer(full, reply_markup=kb)
        else:
            await q.message.edit_text(_truncate(text, _TEXT_MAX), reply_markup=kb)
    except Exception:
        log.debug("client_goto_services edit failed", exc_info=True)
        await q.message.answer(_truncate(text, _TEXT_MAX), reply_markup=kb)

    await state.set_state(BookingStates.choosing_service)
    await q.answer()


@router.callback_query(BookingStates.choosing_service, F.data.startswith("s:"))
async def client_pick_service(
    q: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    if not await _guard_pdn_callback(q, session):
        return
    sid = parse_int(q, 1)
    if sid is None:
        await q.answer("Ошибка", show_alert=True)
        return
    data = await state.get_data()
    master_id = data["master_id"]
    repo = ServiceRepository(session)
    service = await repo.get_by_id_for_master(sid, master_id)
    if not service:
        await q.answer("Услуга недоступна", show_alert=True)
        return

    mrepo = MasterRepository(session)
    master = await mrepo.get_by_id(master_id)
    if not master:
        await q.answer("Ошибка", show_alert=True)
        return

    sub = await SubscriptionService(session).get_effective(master_id)
    if not SubscriptionService(session).allows_booking(sub):
        await q.answer("Запись закрыта", show_alert=True)
        return

    await state.update_data(service_id=service.id)
    await state.set_state(BookingStates.choosing_date)
    tz = master.timezone or settings.default_master_timezone
    price = _format_price_rub(service.price)
    date_caption = (
        f"Услуга: {service.name} ({service.duration_minutes} мин, {price} ₽).\n\n"
        "Выберите день:"
    )
    kb = dates_keyboard(tz)
    if q.message.photo:
        try:
            await q.message.delete()
        except Exception:
            pass
        await q.message.answer(date_caption, reply_markup=kb)
    else:
        await q.message.edit_text(date_caption, reply_markup=kb)
    await q.answer()


@router.callback_query(BookingStates.choosing_date, F.data.startswith("d:"))
async def client_pick_date(
    q: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    if not await _guard_pdn_callback(q, session):
        return
    raw = q.data.split(":", 1)[1]
    day = dt.date.fromisoformat(raw)
    data = await state.get_data()
    master_id = data["master_id"]
    service_id = data["service_id"]

    mrepo = MasterRepository(session)
    master = await mrepo.get_by_id(master_id)
    svc_repo = ServiceRepository(session)
    service = await svc_repo.get_by_id_for_master(service_id, master_id)
    if not master or not service:
        await q.answer("Ошибка", show_alert=True)
        return

    slots = SlotService(session)
    tz = master.timezone or settings.default_master_timezone
    starts = await slots.available_starts_utc(master, service, day)
    if not starts:
        await q.answer("Нет свободных слотов", show_alert=True)
        return

    await state.update_data(local_date_iso=day.isoformat())
    await state.set_state(BookingStates.choosing_time)
    human_day = day.strftime("%d.%m")
    time_caption = (
        f"Услуга: {service.name}.\n"
        f"День: {human_day}.\n\n"
        f"Свободное время с шагом {settings.slot_step_minutes} минут.\n\n"
        "Выберите время:"
    )
    await q.message.edit_text(time_caption, reply_markup=slots_keyboard(starts, tz))
    await q.answer()


@router.callback_query(BookingStates.choosing_time, F.data.startswith("t:"))
async def client_pick_time(
    q: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    if not await _guard_pdn_callback(q, session):
        return
    ts = parse_int(q, 1)
    if ts is None:
        await q.answer("Ошибка", show_alert=True)
        return
    start_utc = dt.datetime.fromtimestamp(ts, tz=ZoneInfo("UTC"))
    data = await state.get_data()
    master_id = data["master_id"]
    service_id = data["service_id"]

    mrepo = MasterRepository(session)
    master = await mrepo.get_by_id(master_id)
    svc_repo = ServiceRepository(session)
    service = await svc_repo.get_by_id_for_master(service_id, master_id)
    if not master or not service:
        await q.answer("Ошибка", show_alert=True)
        return

    await state.update_data(start_ts=ts, booking_ui_msg_id=q.message.message_id)
    await state.set_state(BookingStates.client_name)
    await q.message.edit_text(
        "Для записи мастеру нужны ваши контакты.\n\n"
        "Шаг 1 из 2 — напишите, как к вам обращаться (имя или имя и фамилия):",
    )
    await q.answer()


@router.message(BookingStates.client_name, F.text)
async def booking_receive_name(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    if not await _guard_pdn_message(message, session):
        return
    raw = (message.text or "").strip()
    if len(raw) < 2 or len(raw) > 255:
        return
    await _safe_delete(message)
    data = await state.get_data()
    ui_id = data.get("booking_ui_msg_id")
    if not ui_id:
        return
    await state.update_data(booking_client_name=raw)
    await state.set_state(BookingStates.client_phone)
    await message.bot.edit_message_text(
        "Шаг 2 из 2 — отправьте номер телефона кнопкой ниже.",
        chat_id=message.chat.id,
        message_id=ui_id,
    )
    sent = await message.answer("↓", reply_markup=phone_request_kb())
    await state.update_data(booking_reply_kb_msg_id=sent.message_id)


@router.message(BookingStates.client_phone, F.contact)
async def booking_receive_phone(
    message: Message, session: AsyncSession, state: FSMContext,
) -> None:
    if not await _guard_pdn_message(message, session):
        return
    await _safe_delete(message)
    data = await state.get_data()
    phone = message.contact.phone_number if message.contact else None
    if phone and not str(phone).startswith("+"):
        phone = f"+{phone}"
    if not phone:
        return
    reply_kb_id = data.get("booking_reply_kb_msg_id")
    if reply_kb_id:
        try:
            await message.bot.delete_message(message.chat.id, reply_kb_id)
        except Exception:
            pass
    await state.update_data(booking_reply_kb_msg_id=None, booking_client_phone=phone)
    try:
        stub = await message.answer(".", reply_markup=REPLY_REMOVE)
        await _safe_delete(stub)
    except Exception:
        pass

    master_id = data.get("master_id")
    service_id = data.get("service_id")
    ts = data.get("start_ts")
    ui_id = data.get("booking_ui_msg_id")
    name = data.get("booking_client_name")
    if not all([master_id, service_id, ts, ui_id, name]):
        await state.clear()
        await message.answer("Сессия устарела. Откройте ссылку мастера снова.")
        return

    mrepo = MasterRepository(session)
    master = await mrepo.get_by_id(master_id)
    svc_repo = ServiceRepository(session)
    service = await svc_repo.get_by_id_for_master(service_id, master_id)
    if not master or not service:
        await state.clear()
        await message.answer("Ошибка. Откройте ссылку мастера снова.")
        return

    await state.set_state(BookingStates.client_comment)
    await message.bot.edit_message_text(
        "Комментарий для мастера (по желанию)\n\n"
        "Напишите одним сообщением пожелания, аллергии, уточнения — мастер увидит это "
        "вместе с записью.\n\n"
        "Или нажмите «Пропустить».",
        chat_id=message.chat.id,
        message_id=int(ui_id),
        reply_markup=booking_comment_skip_kb(),
    )


@router.callback_query(BookingStates.client_comment, F.data == "bk:skip_comment")
async def booking_skip_comment(
    q: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    if not await _guard_pdn_callback(q, session):
        return
    await state.update_data(booking_client_note=None)
    await _goto_booking_confirm(q.message, session, state)
    await q.answer()


@router.message(BookingStates.client_comment, F.text)
async def booking_receive_comment(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    if not await _guard_pdn_message(message, session):
        return
    raw = (message.text or "").strip()
    if not raw:
        return
    await _safe_delete(message)
    await state.update_data(booking_client_note=raw[:_BOOKING_NOTE_MAX])
    await _goto_booking_confirm(message, session, state)


@router.message(BookingStates.client_comment)
async def booking_comment_wrong_type(message: Message) -> None:
    await message.answer("Пришлите текст комментария или нажмите «Пропустить» под карточкой выше.")


@router.message(BookingStates.client_phone, F.text)
async def booking_reject_phone_text(message: Message, state: FSMContext) -> None:
    """Телефон только через кнопку «Отправить номер»."""
    await _safe_delete(message)


@router.callback_query(BookingStates.confirm, F.data == "c:n")
async def client_confirm_no(
    q: CallbackQuery,
    state: FSMContext,
) -> None:
    await state.clear()
    await q.message.edit_text("Отменено.")
    await q.answer()


@router.callback_query(BookingStates.confirm, F.data == "c:refresh")
async def client_confirm_refresh_slots(
    q: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    if not await _guard_pdn_callback(q, session):
        return
    data = await state.get_data()
    master_id = data.get("master_id")
    service_id = data.get("service_id")
    raw_day = data.get("local_date_iso")
    if not master_id or not service_id or not raw_day:
        await q.answer("Сессия устарела", show_alert=True)
        return
    day = dt.date.fromisoformat(str(raw_day))
    mrepo = MasterRepository(session)
    master = await mrepo.get_by_id(int(master_id))
    svc_repo = ServiceRepository(session)
    service = await svc_repo.get_by_id_for_master(int(service_id), int(master_id))
    if not master or not service:
        await q.answer("Ошибка", show_alert=True)
        return
    slots = SlotService(session)
    tz = master.timezone or settings.default_master_timezone
    starts = await slots.available_starts_utc(master, service, day)
    if not starts:
        await q.answer("На этот день слотов нет", show_alert=True)
        return
    human_day = day.strftime("%d.%m")
    time_caption = (
        f"Услуга: {service.name}.\n"
        f"День: {human_day}.\n\n"
        f"Свободное время с шагом {settings.slot_step_minutes} минут.\n\n"
        "Выберите время:"
    )
    await state.set_state(BookingStates.choosing_time)
    await q.message.edit_text(time_caption, reply_markup=slots_keyboard(starts, tz))
    await q.answer()


@router.callback_query(BookingStates.confirm, F.data == "c:y")
async def client_confirm_yes(
    q: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
    redis: Any = None,
) -> None:
    if not await _guard_pdn_callback(q, session):
        return
    data = await state.get_data()
    master_id = data["master_id"]
    service_id = data["service_id"]
    ts = data["start_ts"]
    bname = data.get("booking_client_name")
    bphone = data.get("booking_client_phone")
    if not bname or not bphone:
        await q.answer("Нет контактных данных. Начните запись заново.", show_alert=True)
        return

    mrepo = MasterRepository(session)
    master = await mrepo.get_by_id(master_id)
    svc_repo = ServiceRepository(session)
    service = await svc_repo.get_by_id_for_master(service_id, master_id)
    if not master or not service:
        await q.answer("Ошибка", show_alert=True)
        return

    sub = await SubscriptionService(session).get_effective(master_id)
    if not SubscriptionService(session).allows_booking(sub):
        await q.answer("Подписка неактивна", show_alert=True)
        return

    start_utc = dt.datetime.fromtimestamp(int(ts), tz=ZoneInfo("UTC"))
    slot_svc = SlotService(session)
    if not await slot_svc.is_start_bookable(master, service, start_utc):
        await q.answer("Время недоступно", show_alert=True)
        await q.message.edit_text(
            "Это время уже занято или снято из расписания.\n\n"
            "Нажмите «Обновить слоты», чтобы выбрать другое время.",
            reply_markup=confirm_keyboard(),
        )
        return

    book = BookingService(session, q.bot, redis=redis)
    client = await book.ensure_client(
        q.from_user.id,
        str(bname),
        phone=str(bphone),
        username=q.from_user.username,
    )
    note_raw = data.get("booking_client_note")
    client_note = (str(note_raw).strip()[:_BOOKING_NOTE_MAX] if note_raw else None) or None

    appt = await book.create_appointment(
        master=master,
        client=client,
        service=service,
        start_utc=start_utc,
        client_note=client_note,
    )
    if not appt:
        await q.message.edit_text(
            "Это время только что заняли другой клиент.\n\n"
            "Нажмите «Обновить слоты» и выберите другое время — или откройте ссылку мастера снова.",
            reply_markup=confirm_keyboard(),
        )
        await q.answer()
        return
    tz = master.timezone or settings.default_master_timezone
    local = start_utc.astimezone(ZoneInfo(tz))
    salon = await SalonRepository(session).get_by_id(master.salon_id)
    body = build_booking_success_text(
        master=master,
        service=service,
        local_start=local,
        salon=salon,
        client_name=str(bname),
        client_phone=str(bphone),
        client_note=client_note,
    )
    me = await q.bot.get_me()
    uname = me.username or ""
    post_rows: list[list] = []
    if uname and master.slug:
        post_rows.append(
            [
                InlineKeyboardButton(
                    text="Записаться к этому мастеру снова",
                    url=f"https://t.me/{uname}?start={master.slug}",
                ),
            ],
        )
    if master.username:
        post_rows.append(
            [InlineKeyboardButton(text="Написать мастеру в Telegram", url=f"https://t.me/{master.username}")],
        )
    post_kb = InlineKeyboardMarkup(inline_keyboard=post_rows) if post_rows else None
    await state.clear()
    await q.message.edit_text(_truncate(body, _TEXT_MAX), reply_markup=post_kb)
    await q.answer()

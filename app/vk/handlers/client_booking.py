from __future__ import annotations

import datetime as dt
import logging
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.core.constants import Channel
from app.core.legal_copy import consent_gate_text, MSG_NEED_PDN_CONSENT
from app.repositories.master_repo import MasterRepository
from app.repositories.salon_repo import SalonRepository
from app.repositories.service_repo import ServiceRepository
from app.services.booking_flow import (
    build_booking_confirm_text,
    build_booking_success_text,
    build_client_intro_text,
    build_client_services_text,
    normalize_phone,
    truncate_text,
    validate_client_name,
)
from app.services.booking_service import BookingService
from app.services.client_privacy import client_has_pdn_consent, load_client, record_pdn_consent
from app.services.slot_service import SlotService
from app.services.subscription_service import SubscriptionService
from app.vk.keyboards.inline import (
    confirm_kb,
    consent_kb,
    dates_kb,
    empty_kb,
    goto_services_kb,
    services_kb,
    skip_comment_kb,
    slots_kb,
)

log = logging.getLogger(__name__)

_TEXT_MAX = 4096


async def start_vk_booking(ctx, bot, master) -> None:
    await ctx.fsm.update_data(ctx.user_id, master_id=master.id, slug=master.slug)
    svc_repo = ServiceRepository(ctx.session)
    services = await svc_repo.list_for_master(master.id)
    if not services:
        await bot.api.messages.send(peer_id=ctx.peer_id, message="У мастера нет услуг.", random_id=0)
        await ctx.fsm.clear(ctx.user_id)
        return

    cl = await load_client(ctx.session, ctx.user_id, channel=Channel.VK)
    if not client_has_pdn_consent(cl):
        await ctx.fsm.set_state(ctx.user_id, "booking:consent")
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message=consent_gate_text(),
            keyboard=consent_kb(local_dev=settings.local_dev),
            random_id=0,
        )
        return

    await _send_intro(ctx, bot, master)


async def _send_intro(ctx, bot, master) -> None:
    intro = build_client_intro_text(master, channel_label="VK")
    kb = goto_services_kb()
    attachment = master.logo_vk_attachment
    if attachment:
        try:
            await bot.api.messages.send(
                peer_id=ctx.peer_id,
                message=truncate_text(intro, 1024),
                attachment=attachment,
                keyboard=kb,
                random_id=0,
            )
        except Exception:
            log.debug("vk_logo_send_failed master=%s", master.id, exc_info=True)
            await bot.api.messages.send(
                peer_id=ctx.peer_id,
                message=truncate_text(intro, _TEXT_MAX),
                keyboard=kb,
                random_id=0,
            )
    else:
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message=truncate_text(intro, _TEXT_MAX),
            keyboard=kb,
            random_id=0,
        )
    await ctx.fsm.set_state(ctx.user_id, "booking:welcome")


async def handle_vk_booking_payload(ctx, bot, payload: str) -> None:
    if payload == "bk:consent_yes":
        data = await ctx.fsm.get_data(ctx.user_id)
        master_id = data.get("master_id")
        if not master_id:
            await bot.api.messages.send(
                peer_id=ctx.peer_id,
                message="Сессия устарела. Откройте ссылку мастера снова.",
                random_id=0,
            )
            return
        master = await MasterRepository(ctx.session).get_by_id(int(master_id))
        if not master:
            await ctx.fsm.clear(ctx.user_id)
            return
        sub = await SubscriptionService(ctx.session).get_effective(master.id)
        if not SubscriptionService(ctx.session).allows_booking(sub):
            await ctx.fsm.clear(ctx.user_id)
            await bot.api.messages.send(peer_id=ctx.peer_id, message="Запись закрыта.", random_id=0)
            return
        await record_pdn_consent(
            ctx.session, ctx.user_id, channel=Channel.VK, username=None,
        )
        await _send_intro(ctx, bot, master)
        return

    if payload == "client_reset:ask" and settings.local_dev:
        from app.vk.handlers.common import ask_vk_client_reset
        await ask_vk_client_reset(ctx, bot)
        return

    if payload == "bk:services":
        data = await ctx.fsm.get_data(ctx.user_id)
        master_id = data.get("master_id")
        if not master_id:
            return
        cl = await load_client(ctx.session, ctx.user_id, channel=Channel.VK)
        if not client_has_pdn_consent(cl):
            await bot.api.messages.send(peer_id=ctx.peer_id, message=MSG_NEED_PDN_CONSENT, random_id=0)
            return
        services = await ServiceRepository(ctx.session).list_for_master(int(master_id))
        text = build_client_services_text(services)
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message=truncate_text(text, _TEXT_MAX),
            keyboard=services_kb(services),
            random_id=0,
        )
        await ctx.fsm.set_state(ctx.user_id, "booking:service")
        return

    if payload.startswith("s:"):
        sid = int(payload.split(":", 1)[1])
        data = await ctx.fsm.get_data(ctx.user_id)
        master_id = int(data["master_id"])
        service = await ServiceRepository(ctx.session).get_by_id_for_master(sid, master_id)
        master = await MasterRepository(ctx.session).get_by_id(master_id)
        if not service or not master:
            return
        await ctx.fsm.update_data(ctx.user_id, service_id=service.id)
        tz = master.timezone or settings.default_master_timezone
        today = dt.datetime.now(ZoneInfo(tz)).date()
        dates = [today + dt.timedelta(days=i) for i in range(14)]
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message=f"Услуга: {service.name}.\n\nВыберите день:",
            keyboard=dates_kb(dates),
            random_id=0,
        )
        await ctx.fsm.set_state(ctx.user_id, "booking:date")
        return

    if payload.startswith("d:"):
        day = dt.date.fromisoformat(payload.split(":", 1)[1])
        data = await ctx.fsm.get_data(ctx.user_id)
        master_id = int(data["master_id"])
        service_id = int(data["service_id"])
        master = await MasterRepository(ctx.session).get_by_id(master_id)
        service = await ServiceRepository(ctx.session).get_by_id_for_master(service_id, master_id)
        if not master or not service:
            return
        starts = await SlotService(ctx.session).available_starts_utc(master, service, day)
        if not starts:
            await bot.api.messages.send(peer_id=ctx.peer_id, message="Нет свободных слотов.", random_id=0)
            return
        tz = master.timezone or settings.default_master_timezone
        await ctx.fsm.update_data(ctx.user_id, local_date_iso=day.isoformat())
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message=f"День: {day.strftime('%d.%m')}.\n\nВыберите время:",
            keyboard=slots_kb(starts, tz),
            random_id=0,
        )
        await ctx.fsm.set_state(ctx.user_id, "booking:time")
        return

    if payload.startswith("t:"):
        ts = int(payload.split(":", 1)[1])
        await ctx.fsm.update_data(ctx.user_id, start_ts=ts)
        await ctx.fsm.set_state(ctx.user_id, "booking:name")
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message=(
                "Для записи мастеру нужны ваши контакты.\n\n"
                "Шаг 1 из 2 — напишите, как к вам обращаться (имя или имя и фамилия):"
            ),
            keyboard=empty_kb(),
            random_id=0,
        )
        return

    if payload == "bk:skip_comment":
        await ctx.fsm.update_data(ctx.user_id, booking_client_note=None)
        await _send_confirm(ctx, bot)
        return

    if payload == "c:n":
        await ctx.fsm.clear(ctx.user_id)
        await bot.api.messages.send(peer_id=ctx.peer_id, message="Отменено.", random_id=0)
        return

    if payload == "c:refresh":
        data = await ctx.fsm.get_data(ctx.user_id)
        master_id = int(data["master_id"])
        service_id = int(data["service_id"])
        day = dt.date.fromisoformat(str(data["local_date_iso"]))
        master = await MasterRepository(ctx.session).get_by_id(master_id)
        service = await ServiceRepository(ctx.session).get_by_id_for_master(service_id, master_id)
        if not master or not service:
            return
        starts = await SlotService(ctx.session).available_starts_utc(master, service, day)
        tz = master.timezone or settings.default_master_timezone
        await ctx.fsm.set_state(ctx.user_id, "booking:time")
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message=f"День: {day.strftime('%d.%m')}.\n\nВыберите время:",
            keyboard=slots_kb(starts, tz),
            random_id=0,
        )
        return

    if payload == "c:y":
        await _confirm_booking(ctx, bot)
        return


async def handle_vk_booking_text(ctx, bot, text: str) -> None:
    state = await ctx.fsm.get_state(ctx.user_id)
    raw = (text or "").strip()
    if not raw:
        return

    if state == "booking:name":
        name = validate_client_name(raw)
        if not name:
            await bot.api.messages.send(
                peer_id=ctx.peer_id,
                message="Введите имя (от 2 до 255 символов).",
                random_id=0,
            )
            return
        await ctx.fsm.update_data(ctx.user_id, booking_client_name=name)
        await ctx.fsm.set_state(ctx.user_id, "booking:phone")
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message=(
                "Шаг 2 из 2 — напишите номер телефона текстом\n"
                "(например +79001234567 или 89001234567):"
            ),
            random_id=0,
        )
        return

    if state == "booking:phone":
        phone = normalize_phone(raw)
        if not phone:
            await bot.api.messages.send(
                peer_id=ctx.peer_id,
                message="Не удалось распознать номер. Пример: +79001234567",
                random_id=0,
            )
            return
        await ctx.fsm.update_data(ctx.user_id, booking_client_phone=phone)
        await ctx.fsm.set_state(ctx.user_id, "booking:comment")
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message=(
                "Комментарий для мастера (по желанию).\n"
                "Напишите текстом или нажмите «Пропустить»."
            ),
            keyboard=skip_comment_kb(),
            random_id=0,
        )
        return

    if state == "booking:comment":
        await ctx.fsm.update_data(ctx.user_id, booking_client_note=raw[:500])
        await _send_confirm(ctx, bot)


async def _send_confirm(ctx, bot) -> None:
    data = await ctx.fsm.get_data(ctx.user_id)
    master = await MasterRepository(ctx.session).get_by_id(int(data["master_id"]))
    service = await ServiceRepository(ctx.session).get_by_id_for_master(
        int(data["service_id"]), int(data["master_id"]),
    )
    if not master or not service:
        await ctx.fsm.clear(ctx.user_id)
        return
    start_utc = dt.datetime.fromtimestamp(int(data["start_ts"]), tz=ZoneInfo("UTC"))
    tz = master.timezone or settings.default_master_timezone
    local = start_utc.astimezone(ZoneInfo(tz))
    note = data.get("booking_client_note")
    text = build_booking_confirm_text(
        master=master,
        service=service,
        local=local,
        client_name=str(data["booking_client_name"]),
        client_phone=str(data["booking_client_phone"]),
        client_note=str(note).strip() if note else None,
    )
    await ctx.fsm.set_state(ctx.user_id, "booking:confirm")
    await bot.api.messages.send(
        peer_id=ctx.peer_id,
        message=truncate_text(text, _TEXT_MAX),
        keyboard=confirm_kb(),
        random_id=0,
    )


async def _confirm_booking(ctx, bot) -> None:
    data = await ctx.fsm.get_data(ctx.user_id)
    master_id = int(data["master_id"])
    service_id = int(data["service_id"])
    ts = int(data["start_ts"])
    bname = data.get("booking_client_name")
    bphone = data.get("booking_client_phone")
    if not bname or not bphone:
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message="Нет контактных данных. Начните запись заново.",
            random_id=0,
        )
        return

    master = await MasterRepository(ctx.session).get_by_id(master_id)
    service = await ServiceRepository(ctx.session).get_by_id_for_master(service_id, master_id)
    if not master or not service:
        return

    sub = await SubscriptionService(ctx.session).get_effective(master_id)
    if not SubscriptionService(ctx.session).allows_booking(sub):
        await bot.api.messages.send(peer_id=ctx.peer_id, message="Подписка неактивна.", random_id=0)
        return

    start_utc = dt.datetime.fromtimestamp(ts, tz=ZoneInfo("UTC"))
    if not await SlotService(ctx.session).is_start_bookable(master, service, start_utc):
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message="Это время уже занято. Нажмите «Обновить слоты».",
            keyboard=confirm_kb(),
            random_id=0,
        )
        return

    book = BookingService(ctx.session, vk_api=bot.api, redis=ctx.redis)
    client = await book.ensure_client(
        ctx.user_id,
        str(bname),
        channel=Channel.VK,
        phone=str(bphone),
        username=None,
    )
    note_raw = data.get("booking_client_note")
    client_note = (str(note_raw).strip()[:500] if note_raw else None) or None

    appt = await book.create_appointment(
        master=master,
        client=client,
        service=service,
        start_utc=start_utc,
        client_note=client_note,
        source_channel=Channel.VK,
    )
    if not appt:
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message="Это время только что заняли. Нажмите «Обновить слоты».",
            keyboard=confirm_kb(),
            random_id=0,
        )
        return

    tz = master.timezone or settings.default_master_timezone
    local = start_utc.astimezone(ZoneInfo(tz))
    salon = await SalonRepository(ctx.session).get_by_id(master.salon_id)
    body = build_booking_success_text(
        master=master,
        service=service,
        local_start=local,
        salon=salon,
        client_name=str(bname),
        client_phone=str(bphone),
        client_note=client_note,
        messenger_name="ВКонтакте",
    )
    await ctx.fsm.clear(ctx.user_id)
    await bot.api.messages.send(
        peer_id=ctx.peer_id,
        message=truncate_text(body, _TEXT_MAX),
        random_id=0,
    )

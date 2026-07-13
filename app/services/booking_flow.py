"""Общая логика сценария записи клиента (без привязки к TG/VK)."""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal

from app.core.legal_copy import meta_footer_block
from app.models import Master, Salon, Service

_CAPTION_MAX = 1024
_TEXT_MAX = 4096
_BOOKING_NOTE_MAX = 500

_WEEKDAYS_RU = (
    "понедельник",
    "вторник",
    "среда",
    "четверг",
    "пятница",
    "суббота",
    "воскресенье",
)


def format_price_rub(amount: Decimal) -> str:
    q = amount.quantize(Decimal("0.01"))
    if q == q.to_integral_value():
        return str(int(q))
    return str(q)


def truncate_text(s: str, max_len: int) -> str:
    if len(s) <= max_len:
        return s
    return s[: max_len - 1] + "…"


def build_client_intro_text(master: Master, *, channel_label: str = "Telegram") -> str:
    custom = (master.client_welcome_text or "").strip()
    if custom:
        return custom
    rows = [
        "Здравствуйте!",
        "",
        f"Вы записываетесь к мастеру: {master.name}",
    ]
    if master.username and channel_label == "Telegram":
        rows.append(f"Контакт в Telegram: @{master.username}")
    rows.extend(
        [
            "",
            "Когда будете готовы — нажмите кнопку ниже, чтобы перейти к выбору услуги.",
        ]
    )
    return "\n".join(rows)


def build_client_services_text(services: list[Service]) -> str:
    rows = ["Доступные услуги:", ""]
    for s in services:
        price = format_price_rub(s.price)
        rows.append(f"• {s.name} — {s.duration_minutes} мин, {price} ₽")
    rows.extend(
        [
            "",
            "Ниже выберите услугу кнопкой.",
        ]
    )
    return "\n".join(rows)


def build_booking_confirm_text(
    *,
    master: Master,
    service: Service,
    local: dt.datetime,
    client_name: str,
    client_phone: str,
    client_note: str | None = None,
) -> str:
    price = format_price_rub(service.price)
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


def build_booking_success_text(
    *,
    master: Master,
    service: Service,
    local_start: dt.datetime,
    salon: Salon | None,
    client_name: str | None = None,
    client_phone: str | None = None,
    client_note: str | None = None,
    messenger_name: str = "Telegram",
) -> str:
    price = format_price_rub(service.price)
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
    if master.username and messenger_name == "Telegram":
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
            f"Мы напомним о визите в {messenger_name} за день и за два часа до приёма.",
            "Если планы изменятся — предупредите мастера заранее.",
            "",
            "💡 Совет: ссылка на запись к этому мастеру есть под этим сообщением — "
            "так проще прийти повторно.",
        ]
    )
    return "\n".join(lines)


def validate_client_name(raw: str) -> str | None:
    s = (raw or "").strip()
    if len(s) < 2 or len(s) > 255:
        return None
    return s


def normalize_phone(raw: str) -> str | None:
    s = (raw or "").strip().replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    if not s:
        return None
    if s.startswith("8") and len(s) == 11:
        s = "+7" + s[1:]
    elif s.startswith("7") and len(s) == 11:
        s = "+" + s
    elif not s.startswith("+"):
        s = "+" + s
    digits = "".join(ch for ch in s if ch.isdigit())
    if len(digits) < 10:
        return None
    return s

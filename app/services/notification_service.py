import datetime as dt
import logging
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.core.config import settings
from app.utils.timeutils import to_utc
from app.models import Appointment

log = logging.getLogger(__name__)

_RU_WEEKDAY = {
    0: "понедельник",
    1: "вторник",
    2: "среда",
    3: "четверг",
    4: "пятница",
    5: "суббота",
    6: "воскресенье",
}


class NotificationService:
    def __init__(self, bot: Bot) -> None:
        self._bot = bot

    def _reminder_kb(self, appointment_id: int) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="Всё в силе, я приду ✅", callback_data=f"rem:ok:{appointment_id}"
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="У меня не получится ❌", callback_data=f"rem:no:{appointment_id}"
                    )
                ],
            ]
        )

    def _format_dt(self, appt: Appointment, master_tz: str) -> str:
        tz = ZoneInfo(master_tz)
        local = appt.start_time.astimezone(tz)
        return local.strftime("%d.%m.%Y %H:%M")

    async def notify_master_new_booking(
        self,
        *,
        master_telegram_id: int,
        appointment: Appointment,
    ) -> None:
        tz = (
            appointment.master.timezone
            if appointment.master
            else settings.default_master_timezone
        )
        when = self._format_dt(appointment, tz)
        client = appointment.client
        cname = client.name or "Клиент"
        cphone = getattr(client, "phone", None) or "—"
        cusername = getattr(client, "username", None)
        svc = appointment.service.name
        contact_line = f"📞 {cphone}"
        if cusername:
            contact_line += f"  ·  @{cusername}"
        note = (getattr(appointment, "client_note", None) or "").strip()
        if len(note) > 900:
            note = note[:897] + "…"
        note_block = f"\n\n💬 Клиент: {note}" if note else ""
        text = (
            f"Новая запись: {when}\n"
            f"{svc} — {cname}\n"
            f"{contact_line}"
            f"{note_block}"
        )
        try:
            await self._bot.send_message(master_telegram_id, text)
        except Exception:
            log.exception("notify_master_new_booking failed master=%s", master_telegram_id)

    async def notify_client_reminder(
        self,
        *,
        client_telegram_id: int,
        service_name: str,
        master_name: str,
        start_utc: dt.datetime,
        master_tz: str,
    ) -> None:
        when = start_utc.astimezone(ZoneInfo(master_tz)).strftime("%d.%m.%Y %H:%M")
        text = (
            "Напоминаем о вашей записи: "
            f"{service_name} у {master_name} в {when}"
        )
        try:
            await self._bot.send_message(client_telegram_id, text)
        except Exception:
            log.exception("notify_client_reminder failed client=%s", client_telegram_id)

    async def notify_client_reminder_interactive(
        self,
        *,
        appointment: Appointment,
        kind: str,
    ) -> None:
        if not appointment.client or not appointment.master or not appointment.service:
            return
        tz = appointment.master.timezone or settings.default_master_timezone
        local = appointment.start_time.astimezone(ZoneInfo(tz))
        day = local.strftime("%d %B %Y")
        weekday = _RU_WEEKDAY.get(local.weekday(), "")
        hhmm = local.strftime("%H:%M")

        if kind == "24h":
            header = "🔔 Добрый день!\nНапоминаем о записи на завтра."
        elif kind == "2h":
            header = "🔔 Добрый день!\nНапоминаем о записи через 2 часа."
        else:
            header = "🔔 Добрый день!\nНапоминаем о записи."

        # Короткий адрес/локация: берём первую непустую строку из приветствия, если есть.
        addr = ""
        custom = (appointment.master.client_welcome_text or "").strip()
        if custom:
            first = next((ln.strip() for ln in custom.splitlines() if ln.strip()), "")
            if first:
                addr = f" по адресу {first}"

        text = (
            f"{header}\n"
            f"Ждем вас {local.strftime('%d.%m.%Y')}, {weekday}, {hhmm}{addr}\n\n"
            "Всё в силе?"
        )
        try:
            await self._bot.send_message(
                appointment.client.telegram_id,
                text,
                reply_markup=self._reminder_kb(appointment.id),
            )
        except Exception:
            log.exception(
                "notify_client_reminder_interactive failed appt=%s client=%s",
                appointment.id,
                appointment.client.telegram_id,
            )

    async def notify_master_client_response(
        self,
        *,
        appointment: Appointment,
        response: str,
        client_username: str | None,
    ) -> None:
        if not appointment.master or not appointment.service or not appointment.client:
            return
        mt = appointment.master.timezone or settings.default_master_timezone
        local = appointment.start_time.astimezone(ZoneInfo(mt))
        weekday = _RU_WEEKDAY.get(local.weekday(), "")
        when = f"{local.strftime('%d %B %Y')}, {weekday}, {local.strftime('%H:%M')}"
        dur = int(getattr(appointment.service, "duration_minutes", 0) or 0)
        h = dur // 60
        m = dur % 60
        dur_human = f"{h} ч, {m} м." if h else f"{m} м."
        price = getattr(appointment.service, "price", None)
        price_txt = f"{price}₽" if price is not None else "—"
        contact = f"@{client_username}" if client_username else f"id{appointment.client.telegram_id}"
        cphone = getattr(appointment.client, "phone", None)
        if cphone:
            contact = f"{contact}, {cphone}"

        if response == "ok":
            title = "Клиент подтвердил визит🥳"
            tail = "Готовься к встрече! 😎"
        else:
            title = "Клиент отменил визит😔"
            tail = "Свяжитесь с клиентом, если нужно перенести запись."

        text = (
            f"{title}\n\n"
            f"👤 Имя: {appointment.client.name or 'Клиент'}\n"
            f"📞 Контакты: {contact}\n"
            f"🎫 Услуги: {appointment.service.name}\n"
            f"📅 Когда: {when}\n"
            f"⏳ Продолжительность: {dur_human}\n"
            f"💵 Стоимость: {price_txt}\n\n"
            f"{tail}"
        )
        try:
            await self._bot.send_message(appointment.master.telegram_id, text)
        except Exception:
            log.exception(
                "notify_master_client_response failed appt=%s master=%s",
                appointment.id,
                appointment.master.telegram_id,
            )

    async def notify_master_cancelled_booking(
        self,
        *,
        master_telegram_id: int,
        appointment: Appointment,
        reason: str | None = None,
    ) -> None:
        tz = (
            appointment.master.timezone
            if appointment.master
            else settings.default_master_timezone
        )
        local = appointment.start_time.astimezone(ZoneInfo(tz))
        when_date = local.strftime("%d.%m.%Y")
        when_time = local.strftime("%H:%M")
        weekday = _RU_WEEKDAY.get(local.weekday(), "")
        client = appointment.client
        cname = (client.name or "Клиент") if client else "Клиент"
        cphone = (getattr(client, "phone", None) or "") if client else ""
        cusername = (getattr(client, "username", None) or "") if client else ""
        svc = appointment.service.name if appointment.service else "Услуга"

        contact_parts = []
        if cphone:
            contact_parts.append(f"📞 {cphone}")
        if cusername:
            contact_parts.append(f"💬 @{cusername}")
        contact_line = "  ·  ".join(contact_parts) if contact_parts else "—"

        text = (
            "❌ Запись отменена\n\n"
            f"📅 {when_date}, {weekday}\n"
            f"⏰ {when_time}\n"
            f"👤 {cname}\n"
            f"{contact_line}\n"
            f"💅 {svc}"
        )
        if reason:
            text += f"\n\n💬 Причина: {reason}"
        try:
            await self._bot.send_message(master_telegram_id, text)
        except Exception:
            log.exception("notify_master_cancelled_booking failed master=%s", master_telegram_id)

    async def notify_client_cancelled_booking(
        self,
        *,
        appointment: Appointment,
        reason: str | None = None,
    ) -> None:
        if not appointment.client or not appointment.master or not appointment.service:
            return
        tz = appointment.master.timezone or settings.default_master_timezone
        local = appointment.start_time.astimezone(ZoneInfo(tz))
        when_date = local.strftime("%d.%m.%Y")
        when_time = local.strftime("%H:%M")
        weekday = _RU_WEEKDAY.get(local.weekday(), "")

        text = (
            "❌ Ваша запись отменена\n\n"
            f"📅 {when_date}, {weekday}\n"
            f"⏰ {when_time}\n"
            f"💅 {appointment.service.name}\n"
            f"👤 Мастер: {appointment.master.name}"
        )
        if reason:
            text += f"\n\n💬 Комментарий мастера: {reason}"
        text += "\n\nЕсли хотите записаться снова — откройте ссылку мастера."
        try:
            await self._bot.send_message(appointment.client.telegram_id, text)
        except Exception:
            log.exception(
                "notify_client_cancelled_booking failed appt=%s client=%s",
                appointment.id,
                appointment.client.telegram_id,
            )

    async def notify_master_daily_digest(self, master_telegram_id: int, count: int) -> None:
        text = f"Сегодня у вас {count} записей"
        try:
            await self._bot.send_message(master_telegram_id, text)
        except Exception:
            log.exception("notify_master_daily_digest failed master=%s", master_telegram_id)

    async def notify_subscription_warning(self, master_telegram_id: int, expires_at: dt.datetime) -> None:
        when = to_utc(expires_at).astimezone(ZoneInfo(settings.timezone)).strftime("%d.%m.%Y")
        text = f"Подписка заканчивается {when}. Нажмите «Подписка» → «Продлить»."
        try:
            await self._bot.send_message(master_telegram_id, text)
        except Exception:
            log.exception("notify_subscription_warning failed master=%s", master_telegram_id)

    async def notify_subscription_expired(self, master_telegram_id: int) -> None:
        text = (
            "⚠️ Срок подписки истёк.\n"
            "Новые записи для клиентов по вашей ссылке закрыты, пока вы не продлите доступ.\n\n"
            "Откройте меню → «Подписка» → «Продлить»."
        )
        try:
            await self._bot.send_message(master_telegram_id, text)
        except Exception:
            log.exception("notify_subscription_expired failed master=%s", master_telegram_id)

    async def notify_master_subscription_paid(
        self,
        *,
        master_telegram_id: int,
        plan_title: str,
        expires_at: dt.datetime,
        amount_rub: str,
    ) -> None:
        """После успешной оплаты YooKassa (webhook payment.succeeded)."""
        when = to_utc(expires_at).astimezone(ZoneInfo(settings.timezone)).strftime("%d.%m.%Y %H:%M")
        text = (
            "✅ Оплата прошла успешно, подписка продлена.\n"
            f"Тариф: {plan_title}\n"
            f"Действует до: {when}\n"
            f"Сумма: {amount_rub} ₽"
        )
        try:
            await self._bot.send_message(master_telegram_id, text)
        except Exception:
            log.exception("notify_master_subscription_paid failed master=%s", master_telegram_id)

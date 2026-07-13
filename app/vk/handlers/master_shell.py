from __future__ import annotations

import datetime as dt
import io
import logging
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.core.constants import Channel, SalonMode
from app.repositories.appointment_repo import AppointmentRepository
from app.repositories.master_repo import MasterRepository
from app.repositories.schedule_repo import ScheduleRepository
from app.services.account_linking import create_link_code
from app.services.subscription_service import SubscriptionService
from app.vk.handlers.master_onboarding import start_vk_master_registration
from app.vk.keyboards.inline import master_main_kb, subscription_pay_kb
from app.vk.utils import vk_random_id

log = logging.getLogger(__name__)

_WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


async def handle_vk_master_command(ctx, bot, text: str) -> None:
    if ctx.master:
        sub = await SubscriptionService(ctx.session).get_effective(ctx.master.id)
        expired = not SubscriptionService(ctx.session).allows_booking(sub)
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message=f"Меню мастера — {ctx.master.name}",
            keyboard=master_main_kb(expired=expired, local_dev=settings.local_dev),
            random_id=vk_random_id(),
        )
        return

    parts = text.strip().split()
    if len(parts) >= 2 and settings.master_invite_code:
        if parts[1].strip() != settings.master_invite_code:
            await bot.api.messages.send(
                peer_id=ctx.peer_id,
                message="Неверный код приглашения.",
                random_id=vk_random_id(),
            )
            return

    await start_vk_master_registration(ctx, bot)


async def handle_vk_master_menu(ctx, bot, payload_or_text: str) -> None:
    if ctx.role != "master" or ctx.master is None:
        await bot.api.messages.send(peer_id=ctx.peer_id, message="Доступно только мастерам.", random_id=0)
        return

    m = ctx.master
    key = payload_or_text.strip()

    if key in ("menu:panel", "📋 Записи"):
        await _show_panel(ctx, bot, m)
        return
    if key in ("menu:sched", "📅 График"):
        await _show_schedule(ctx, bot, m)
        return
    if key in ("menu:settings", "⚙️ Настройки"):
        await _show_settings(ctx, bot, m)
        return
    if key in ("menu:sub", "💳 Подписка", "Подписка"):
        await _show_subscription(ctx, bot, m)
        return
    if key in ("menu:export", "📊 Выгрузка"):
        await _ask_export_period(ctx, bot)
        return
    if key == "sub:pay":
        from app.services.yookassa_service import YooKassaService

        yk = YooKassaService()
        if not yk.is_configured():
            await bot.api.messages.send(
                peer_id=ctx.peer_id, message="Оплата не настроена.", random_id=0,
            )
            return
        sub = await SubscriptionService(ctx.session).get_effective(m.id)
        plan_type = sub.plan_type if sub else "solo"
        try:
            url, _pid = yk.create_subscription_payment(m.id, m.salon_id, plan_type)
        except Exception:
            log.exception("vk_yookassa_create_failed master=%s", m.id)
            await bot.api.messages.send(
                peer_id=ctx.peer_id,
                message="Не удалось создать платёж. Попробуйте позже.",
                random_id=0,
            )
            return
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message=f"Оплата подписки:\n{url}",
            random_id=0,
        )
        return
    if key == "menu:link_tg":
        code = await create_link_code(
            ctx.redis,
            master_id=m.id,
            source_channel=Channel.VK,
            target_channel=Channel.TELEGRAM,
        )
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message=(
                f"Код привязки Telegram (10 мин):\n\n{code}\n\n"
                "В Telegram отправьте: /link КОД"
            ),
            random_id=0,
        )
        return
    if key.startswith("export:"):
        await _do_export(ctx, bot, m, key.split(":", 1)[1])
        return

    sub = await SubscriptionService(ctx.session).get_effective(m.id)
    expired = not SubscriptionService(ctx.session).allows_booking(sub)
    await bot.api.messages.send(
        peer_id=ctx.peer_id,
        message="Выберите раздел меню:",
        keyboard=master_main_kb(expired=expired, local_dev=settings.local_dev),
        random_id=0,
    )


async def _show_panel(ctx, bot, m) -> None:
    tz = ZoneInfo(m.timezone or settings.default_master_timezone)
    today = dt.datetime.now(tz=tz).date()
    start = dt.datetime.combine(today, dt.time.min, tzinfo=tz).astimezone(ZoneInfo("UTC"))
    end = start + dt.timedelta(days=1)
    rows = await AppointmentRepository(ctx.session).list_for_master_range(m.id, start, end)
    if not rows:
        await bot.api.messages.send(peer_id=ctx.peer_id, message="На сегодня записей нет.", random_id=0)
        return
    lines = [f"📋 Записи на сегодня ({today.strftime('%d.%m')})", ""]
    for a in rows[:20]:
        local = a.start_time.astimezone(tz)
        cname = (a.client.name or "Клиент") if a.client else "Клиент"
        svc = a.service.name if a.service else "—"
        lines.append(f"• {local.strftime('%H:%M')} — {svc}, {cname}")
    await bot.api.messages.send(
        peer_id=ctx.peer_id,
        message="\n".join(lines)[:3900],
        random_id=0,
    )


async def _show_schedule(ctx, bot, m) -> None:
    sched = await ScheduleRepository(ctx.session).list_all_for_master(m.id)
    if not sched:
        await bot.api.messages.send(peer_id=ctx.peer_id, message="График не задан.", random_id=0)
        return
    lines = ["📅 График работы", ""]
    for s in sorted(sched, key=lambda x: x.weekday):
        if s.is_day_off:
            lines.append(f"{_WEEKDAYS[s.weekday]}: выходной")
        else:
            lines.append(f"{_WEEKDAYS[s.weekday]}: {s.start_time}–{s.end_time}")
    lines.append("\nРедактирование графика — в Telegram-версии бота.")
    await bot.api.messages.send(peer_id=ctx.peer_id, message="\n".join(lines), random_id=0)


async def _show_settings(ctx, bot, m) -> None:
    from app.vk.keyboards.inline import _kb, _cb

    rows = [
        f"⚙️ Настройки\n\nИмя: {m.name}\nSlug: {m.slug}\nTZ: {m.timezone}",
    ]
    if m.vk_user_id and not m.telegram_id:
        rows.append("\nПривязать Telegram: нажмите кнопку ниже.")
    elif m.telegram_id and not m.vk_user_id:
        rows.append("\nTelegram уже привязан.")
    elif m.telegram_id and m.vk_user_id:
        rows.append("\nОба канала привязаны ✅")

    kb = _kb([[_cb("Привязать Telegram", "menu:link_tg")]]) if not m.telegram_id else None
    await bot.api.messages.send(
        peer_id=ctx.peer_id,
        message="\n".join(rows),
        keyboard=kb,
        random_id=0,
    )


async def _show_subscription(ctx, bot, m) -> None:
    sub = await SubscriptionService(ctx.session).get_effective(m.id)
    if not sub:
        text = "Подписка не найдена."
    else:
        exp = sub.expires_at.astimezone(ZoneInfo(m.timezone or settings.default_master_timezone))
        text = f"💳 Подписка\n\nСтатус: {sub.status}\nДействует до: {exp.strftime('%d.%m.%Y %H:%M')}"
    await bot.api.messages.send(
        peer_id=ctx.peer_id,
        message=text,
        keyboard=subscription_pay_kb(),
        random_id=0,
    )


async def _ask_export_period(ctx, bot) -> None:
    from app.vk.keyboards.inline import _kb, _cb

    kb = _kb([
        [_cb("Сегодня", "export:today"), _cb("Неделя", "export:week")],
        [_cb("Месяц", "export:month"), _cb("30 дней", "export:past30")],
    ])
    await bot.api.messages.send(
        peer_id=ctx.peer_id,
        message="📊 Выгрузка — выберите период:",
        keyboard=kb,
        random_id=0,
    )


async def _do_export(ctx, bot, m, mode: str) -> None:
    import csv

    tz = ZoneInfo(m.timezone or settings.default_master_timezone)
    today = dt.datetime.now(tz=tz).date()
    if mode == "today":
        s = dt.datetime.combine(today, dt.time.min, tzinfo=tz)
        e = s + dt.timedelta(days=1)
        label = "Сегодня"
    elif mode == "week":
        mon = today - dt.timedelta(days=today.weekday())
        s = dt.datetime.combine(mon, dt.time.min, tzinfo=tz)
        e = s + dt.timedelta(days=7)
        label = "Неделя"
    elif mode == "month":
        first = today.replace(day=1)
        nxt = first.replace(month=first.month + 1) if first.month < 12 else first.replace(year=first.year + 1, month=1)
        s = dt.datetime.combine(first, dt.time.min, tzinfo=tz)
        e = dt.datetime.combine(nxt, dt.time.min, tzinfo=tz)
        label = "Месяц"
    else:
        s = dt.datetime.combine(today - dt.timedelta(days=30), dt.time.min, tzinfo=tz)
        e = dt.datetime.combine(today + dt.timedelta(days=1), dt.time.min, tzinfo=tz)
        label = "30 дней"

    rows = await AppointmentRepository(ctx.session).list_for_master_range(
        m.id, s.astimezone(ZoneInfo("UTC")), e.astimezone(ZoneInfo("UTC")),
    )
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Дата", "Время", "Услуга", "Клиент", "Телефон", "Статус"])
    for a in rows:
        local = a.start_time.astimezone(tz)
        writer.writerow([
            local.strftime("%d.%m.%Y"),
            local.strftime("%H:%M"),
            a.service.name if a.service else "—",
            (a.client.name or "—") if a.client else "—",
            (a.client.phone or "—") if a.client else "—",
            a.status,
        ])
    csv_text = buf.getvalue()
    preview = f"📊 {label}: {len(rows)} записей\n\n" + (csv_text[:3500] if len(csv_text) <= 3500 else csv_text[:3500] + "\n…")
    await bot.api.messages.send(peer_id=ctx.peer_id, message=preview, random_id=0)

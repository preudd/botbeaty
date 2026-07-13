"""VK inline-клавиатуры (JSON-строка для API)."""

from __future__ import annotations

import json
from typing import Any


def _kb(buttons: list[list[dict[str, Any]]], *, inline: bool = True) -> str:
    payload = {
        "one_time": False,
        "inline": inline,
        "buttons": buttons,
    }
    return json.dumps(payload, ensure_ascii=False)


def _cb(label: str, payload: str, color: str = "primary") -> dict[str, Any]:
    return {
        "action": {
            "type": "text",
            "label": label[:40],
            "payload": json.dumps({"cmd": payload}, ensure_ascii=False),
        },
        "color": color,
    }


def empty_kb() -> str:
    return _kb([])


def consent_kb(*, local_dev: bool = False) -> str:
    rows = [[_cb("✅ Согласен", "bk:consent_yes", "positive")]]
    if local_dev:
        rows.append([_cb("👤 Сбросить клиентские данные", "client_reset:ask", "negative")])
    return _kb(rows)


def goto_services_kb() -> str:
    return _kb([[_cb("Выбрать услугу", "bk:services")]])


def services_kb(services: list) -> str:
    rows: list[list[dict]] = []
    for s in services:
        rows.append([_cb(s.name[:40], f"s:{s.id}")])
    return _kb(rows)


def dates_kb(dates: list) -> str:
    rows: list[list[dict]] = []
    row: list[dict] = []
    for d in dates:
        row.append(_cb(d.strftime("%d.%m"), f"d:{d.isoformat()}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return _kb(rows)


def slots_kb(starts: list, tz) -> str:
    from zoneinfo import ZoneInfo

    rows: list[list[dict]] = []
    row: list[dict] = []
    zi = ZoneInfo(tz)
    for start in starts:
        local = start.astimezone(zi)
        row.append(_cb(local.strftime("%H:%M"), f"t:{int(start.timestamp())}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return _kb(rows)


def confirm_kb() -> str:
    return _kb([
        [_cb("Подтвердить", "c:y", "positive"), _cb("Отмена", "c:n", "negative")],
        [_cb("Обновить слоты", "c:refresh")],
    ])


def skip_comment_kb() -> str:
    return _kb([[_cb("Пропустить", "bk:skip_comment")]])


def reminder_response_kb(appointment_id: int) -> str:
    return _kb([
        [_cb("Всё в силе ✅", f"rem:ok:{appointment_id}", "positive")],
        [_cb("Не получится ❌", f"rem:no:{appointment_id}", "negative")],
    ])


def subscription_pay_kb() -> str:
    return _kb([[_cb("Оплатить подписку", "sub:pay", "positive")]])


def master_main_kb(*, expired: bool = False, local_dev: bool = False) -> str:
    if expired:
        rows = [[_cb("Подписка", "menu:sub")]]
        if local_dev:
            rows.append([_cb("🔄 Сброс для теста", "test_reset:ask")])
        return _kb(rows, inline=False)
    rows = [
        [_cb("📋 Записи", "menu:panel"), _cb("📅 График", "menu:sched")],
        [_cb("⚙️ Настройки", "menu:settings"), _cb("💳 Подписка", "menu:sub")],
        [_cb("📊 Выгрузка", "menu:export")],
    ]
    if local_dev:
        rows.append([_cb("🔄 Сброс для теста", "test_reset:ask")])
    return _kb(rows, inline=False)


def link_vk_kb(code: str) -> str:
    return _kb([[_cb(f"Код: {code}", "noop")]])

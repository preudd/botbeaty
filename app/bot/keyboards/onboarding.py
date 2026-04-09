"""Keyboards for step-card onboarding UX."""
from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

from app.core.config import settings
from app.core.legal_copy import meta_footer_block

TOTAL_STEPS = 7

SERVICE_TEMPLATES = [
    "Маникюр",
    "Педикюр",
    "Брови",
    "Ресницы",
    "Массаж",
    "Женская стрижка",
    "Мужская стрижка",
    "Мелирование",
    "Окрашивание",
]

POPULAR_TZ = [
    "Europe/Kaliningrad",
    "Europe/Moscow",
    "Europe/Samara",
    "Asia/Yekaterinburg",
    "Asia/Omsk",
    "Asia/Krasnoyarsk",
    "Asia/Irkutsk",
    "Asia/Yakutsk",
    "Asia/Vladivostok",
]

REPLY_REMOVE = ReplyKeyboardRemove()


def _val(v: str | None, placeholder: str = "* заполнить") -> str:
    return v if v else placeholder


def _nav_row(step: int, can_forward: bool = True) -> list[InlineKeyboardButton]:
    row: list[InlineKeyboardButton] = []
    if step > 1:
        row.append(InlineKeyboardButton(text="⬅️ Назад", callback_data="onb:nav:back"))
    else:
        row.append(InlineKeyboardButton(text="🚫 Назад", callback_data="onb:noop"))
    row.append(InlineKeyboardButton(text=f"Шаг {step}/{TOTAL_STEPS}", callback_data="onb:noop"))
    if can_forward:
        row.append(InlineKeyboardButton(text="Вперед ➡️", callback_data="onb:nav:fwd"))
    else:
        row.append(InlineKeyboardButton(text="Вперед 🚫", callback_data="onb:nav:fwd_disabled"))
    return row


# ── Step 1: Профиль ──

def step1_text(data: dict) -> str:
    return (
        "Профиль создан, отлично!\n"
        "Теперь нужно заполнить информацию о вас.\n"
        "Нажмите на кнопки, чтобы заполнить данные.\n\n"
        "⚠️ Обязательно выберите формат работы: нажмите кнопку «Формат» и "
        "переключайте между «Работаю один» и «Салон», пока не будет нужный "
        "вариант — без этого нельзя перейти к следующему шагу."
    )


def step1_kb(data: dict) -> InlineKeyboardMarkup:
    name = data.get("first_name")
    wt = data.get("work_type")
    wt_label = {"solo": "Работаю один", "salon": "Салон"}.get(wt or "", "")
    rows = [
        [
            InlineKeyboardButton(text="Имя", callback_data="onb:edit:first_name"),
            InlineKeyboardButton(text=_val(name), callback_data="onb:edit:first_name"),
        ],
        [
            InlineKeyboardButton(text="Формат", callback_data="onb:toggle:work_type"),
            InlineKeyboardButton(text=_val(wt_label, "* выбрать"), callback_data="onb:toggle:work_type"),
        ],
        _nav_row(1, can_forward=bool(name and wt)),
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ── Step 2: Локация ──

def step2_text(data: dict) -> str:
    return (
        "Укажите вашу рабочую локацию.\n"
        "Название увидят клиенты, адрес поможет им вас найти.\n"
        'Если работаете онлайн — напишите «онлайн» в поле Адрес.'
    )


def step2_kb(data: dict) -> InlineKeyboardMarkup:
    studio = data.get("studio_name")
    city = data.get("city")
    address = data.get("address")
    rows = [
        [
            InlineKeyboardButton(text="Название", callback_data="onb:edit:studio_name"),
            InlineKeyboardButton(text=_val(studio), callback_data="onb:edit:studio_name"),
        ],
        [
            InlineKeyboardButton(text="Город", callback_data="onb:edit:city"),
            InlineKeyboardButton(text=_val(city), callback_data="onb:edit:city"),
        ],
        [
            InlineKeyboardButton(text="Адрес", callback_data="onb:edit:address"),
            InlineKeyboardButton(text=_val(address), callback_data="onb:edit:address"),
        ],
        _nav_row(2, can_forward=bool(studio and city and address)),
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ── Step 3: Часовой пояс ──

def step3_text(data: dict) -> str:
    tz = data.get("timezone") or "не определён"
    return (
        "Ваш часовой пояс был определён. Проверьте на правильность.\n"
        "Если часовой пояс выбран неверно, измените его вручную.\n\n"
        f"Текущий: {tz}"
    )


def step3_kb(data: dict) -> InlineKeyboardMarkup:
    tz = data.get("timezone")
    rows: list[list[InlineKeyboardButton]] = []
    for t in POPULAR_TZ:
        mark = " ✅" if t == tz else ""
        rows.append([InlineKeyboardButton(text=f"{t}{mark}", callback_data=f"onb:tz:{t}")])
    rows.append(_nav_row(3, can_forward=bool(tz)))
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ── Step 4: Напоминания ──

def step4_text(data: dict) -> str:
    return (
        "Напоминания клиентам\n\n"
        "Клиенты автоматически получают напоминания о визите за сутки и за 2 часа "
        "до записи. Это обязательная часть сервиса — отключить напоминания нельзя, "
        "так мы помогаем снизить количество пропусков."
    )


def step4_kb(data: dict) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="Напоминания включены ✅", callback_data="onb:noop")],
        _nav_row(4, can_forward=True),
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ── Step 5: Услуги ──

def _svc_list_text(services: list[dict]) -> str:
    if not services:
        return "Услуг пока нет."
    lines = []
    for i, s in enumerate(services, 1):
        lines.append(f"{i}. {s['name']} — {s['duration_minutes']} мин, {s['price']} ₽")
    return "\n".join(lines)


def step5_text(data: dict) -> str:
    services = data.get("services") or []
    return (
        "Укажите, чем вы занимаетесь. "
        "Добавим услуги, на которые можно записаться.\n\n"
        + _svc_list_text(services)
    )


def step5_kb(data: dict) -> InlineKeyboardMarkup:
    services = data.get("services") or []
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="Выбрать из списка", callback_data="onb:svc:templates")],
        [InlineKeyboardButton(text="➕ Добавить свою услугу", callback_data="onb:svc:custom")],
    ]
    if services:
        rows.append([InlineKeyboardButton(text="🗑 Удалить последнюю", callback_data="onb:svc:del_last")])
    rows.append(_nav_row(5, can_forward=bool(services)))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def svc_templates_kb() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=n, callback_data=f"onb:svc:tpl:{i}")]
        for i, n in enumerate(SERVICE_TEMPLATES)
    ]
    rows.append([InlineKeyboardButton(text="➕ Добавить свою услугу", callback_data="onb:svc:custom")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад к услугам", callback_data="onb:svc:back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ── Step 6: Контакты ──

def step6_text(data: dict) -> str:
    tg = data.get("tg_username") or ""
    tg_line = f"Telegram: @{tg}" if tg else "Telegram: будет подтянут автоматически"
    return (
        "Добавьте контакты, чтобы клиенты могли связаться с вами.\n"
        "Нажмите на кнопку поля, чтобы заполнить.\n"
        "Можно пропустить — нажмите «Вперед».\n\n"
        f"{tg_line}"
        f"{meta_footer_block()}"
    )


def step6_kb(data: dict) -> InlineKeyboardMarkup:
    c = data.get("contacts") or {}
    rows = [
        [
            InlineKeyboardButton(text="📱 Телефон", callback_data="onb:phone"),
            InlineKeyboardButton(text=_val(c.get("phone")), callback_data="onb:phone"),
        ],
        [
            InlineKeyboardButton(text="Instagram", callback_data="onb:edit:c_instagram"),
            InlineKeyboardButton(text=_val(c.get("instagram"), "—"), callback_data="onb:edit:c_instagram"),
        ],
        [
            InlineKeyboardButton(text="WhatsApp", callback_data="onb:edit:c_whatsapp"),
            InlineKeyboardButton(text=_val(c.get("whatsapp"), "—"), callback_data="onb:edit:c_whatsapp"),
        ],
        [
            InlineKeyboardButton(text="VK", callback_data="onb:edit:c_vk"),
            InlineKeyboardButton(text=_val(c.get("vk"), "—"), callback_data="onb:edit:c_vk"),
        ],
        [
            InlineKeyboardButton(text="MAX", callback_data="onb:edit:c_max"),
            InlineKeyboardButton(text=_val(c.get("max"), "—"), callback_data="onb:edit:c_max"),
        ],
        _nav_row(6, can_forward=True),
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ── Step 7: Итог ──

def step7_text(data: dict) -> str:
    name = data.get("first_name") or "Мастер"
    studio = data.get("studio_name") or name
    city = data.get("city") or ""
    address = data.get("address") or ""
    tz = data.get("timezone") or "Europe/Moscow"
    services = data.get("services") or []
    svc_count = len(services)
    wt = {"solo": "Один мастер", "salon": "Салон"}.get(data.get("work_type", ""), "—")
    rem = "включены (обязательно)"
    contacts = data.get("contacts") or {}
    c_lines = []
    for key, label in [
        ("phone", "Телефон"),
        ("instagram", "Instagram"),
        ("whatsapp", "WhatsApp"),
        ("vk", "VK"),
        ("max", "MAX"),
    ]:
        v = contacts.get(key)
        if v:
            c_lines.append(f"• {label}: {v}")
    c_block = "\n".join(c_lines) if c_lines else "• не указаны"
    return (
        "Всё готово к запуску ✨\n"
        "Пожалуйста, проверьте данные перед началом работы:\n\n"
        f"• Имя: {name}\n"
        f"• Формат: {wt}\n"
        f"• Студия: {studio}\n"
        f"• Город: {city}\n"
        f"• Адрес: {address}\n"
        f"• Часовой пояс: {tz}\n"
        f"• Напоминания: {rem}\n"
        f"• Услуг: {svc_count}\n\n"
        f"Контакты:\n{c_block}\n\n"
        f"После запуска вам будет активирована пробная подписка на {settings.trial_days} дней — "
        "можно принимать записи без оплаты.\n"
        "С тарифами после окончания подписки можно ознакомиться в меню мастера: кнопка «Подписка».\n\n"
        "Если всё верно, нажмите «Запустить бота» 🚀"
    )


def step7_kb(data: dict) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚀 Запустить бота", callback_data="onb:finish")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="onb:nav:back")],
        ]
    )


# ── Preset buttons for service duration & price ──

DURATION_PRESETS = [15, 30, 45, 60, 90, 120]
PRICE_PRESETS = [500, 1000, 1500, 2000, 2500, 3000, 5000]


def svc_duration_kb() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    pair: list[InlineKeyboardButton] = []
    for d in DURATION_PRESETS:
        pair.append(InlineKeyboardButton(text=f"{d} мин", callback_data=f"onb:dur:{d}"))
        if len(pair) == 3:
            rows.append(pair)
            pair = []
    if pair:
        rows.append(pair)
    rows.append([InlineKeyboardButton(text="Другое (ввести)", callback_data="onb:dur:custom")])
    rows.append([InlineKeyboardButton(text="❌ Отменить услугу", callback_data="onb:svc:back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def svc_price_kb() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    pair: list[InlineKeyboardButton] = []
    for p in PRICE_PRESETS:
        pair.append(InlineKeyboardButton(text=f"{p} ₽", callback_data=f"onb:price:{p}"))
        if len(pair) == 3:
            rows.append(pair)
            pair = []
    if pair:
        rows.append(pair)
    rows.append([InlineKeyboardButton(text="Другое (ввести)", callback_data="onb:price:custom")])
    rows.append([InlineKeyboardButton(text="❌ Отменить услугу", callback_data="onb:svc:back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ── Shared utility keyboards ──

def editing_cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="onb:edit:cancel")]]
    )


def phone_request_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Отправить номер телефона", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )

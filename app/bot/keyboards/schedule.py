import datetime as dt

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.models.schedule import Schedule

DAY_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
DAY_FULL = [
    "Понедельник", "Вторник", "Среда", "Четверг",
    "Пятница", "Суббота", "Воскресенье",
]

START_PRESETS: list[dt.time] = [
    dt.time(h, 0) for h in range(7, 15)
]

END_PRESETS: list[dt.time] = [
    dt.time(h, 0) for h in range(15, 24)
]


def _fmt(t: dt.time) -> str:
    return t.strftime("%H:%M")


def schedule_week_text(schedules: list[Schedule]) -> str:
    by_dow: dict[int, Schedule] = {s.day_of_week: s for s in schedules}
    lines = ["📅 График работы\n"]
    for dow in range(7):
        name = DAY_SHORT[dow]
        if dow in by_dow:
            s = by_dow[dow]
            lines.append(f"{name}  {_fmt(s.start_time)} – {_fmt(s.end_time)}  ✅")
        else:
            lines.append(f"{name}  выходной  ❌")
    lines.append("\nНажмите на день, чтобы изменить:")
    return "\n".join(lines)


def schedule_week_kb(schedules: list[Schedule]) -> InlineKeyboardMarkup:
    by_dow: dict[int, Schedule] = {s.day_of_week: s for s in schedules}
    rows: list[list[InlineKeyboardButton]] = []
    for dow in range(7):
        name = DAY_SHORT[dow]
        if dow in by_dow:
            s = by_dow[dow]
            label = f"{name}  {_fmt(s.start_time)}–{_fmt(s.end_time)}  ✅"
        else:
            label = f"{name}  выходной  ❌"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"sch:day:{dow}")])
    rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="wiz:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def schedule_day_text(dow: int, schedule: Schedule | None) -> str:
    name = DAY_FULL[dow]
    if schedule:
        return (
            f"📅 {name}\n\n"
            f"Начало: {_fmt(schedule.start_time)}\n"
            f"Конец: {_fmt(schedule.end_time)}\n\n"
            "Верхние кнопки — начало смены\n"
            "Нижние кнопки — конец смены"
        )
    return (
        f"📅 {name}\n\n"
        "Сейчас: выходной\n\n"
        "Нажмите «Сделать рабочим», чтобы включить этот день."
    )


def schedule_day_kb(dow: int, schedule: Schedule | None) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if schedule:
        start_top: list[InlineKeyboardButton] = []
        start_bot: list[InlineKeyboardButton] = []
        for i, t in enumerate(START_PRESETS):
            label = f"·{_fmt(t)}·" if t == schedule.start_time else _fmt(t)
            btn = InlineKeyboardButton(
                text=label,
                callback_data=f"sch:sh:{dow}:{t.hour}:{t.minute}",
            )
            (start_top if i < 4 else start_bot).append(btn)
        rows.append(start_top)
        if start_bot:
            rows.append(start_bot)

        end_top: list[InlineKeyboardButton] = []
        end_bot: list[InlineKeyboardButton] = []
        for i, t in enumerate(END_PRESETS):
            label = f"·{_fmt(t)}·" if t == schedule.end_time else _fmt(t)
            btn = InlineKeyboardButton(
                text=label,
                callback_data=f"sch:eh:{dow}:{t.hour}:{t.minute}",
            )
            (end_top if i < 5 else end_bot).append(btn)
        rows.append(end_top)
        if end_bot:
            rows.append(end_bot)

        rows.append([
            InlineKeyboardButton(text="❌ Выходной", callback_data=f"sch:off:{dow}"),
        ])
    else:
        rows.append([
            InlineKeyboardButton(text="✅ Сделать рабочим", callback_data=f"sch:on:{dow}"),
        ])

    rows.append([
        InlineKeyboardButton(text="◀️ К графику", callback_data="sch:week"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)

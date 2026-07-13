import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.core.legal_copy import PRIVACY_POLICY_URL
from app.models import Service
from app.services.pagination import paginate


def master_registration_mode_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="Я работаю один", callback_data="reg:mode:solo"))
    kb.row(InlineKeyboardButton(text="Салон, несколько мастеров", callback_data="reg:mode:multi"))
    return kb.as_markup()


def master_settings_root_kb(*, show_salon_team: bool = False) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="Ссылка для записи клиентов", callback_data="mst:link"))
    kb.row(InlineKeyboardButton(text="Привязать ВКонтакте", callback_data="mst:link_vk"))
    kb.row(InlineKeyboardButton(text="Загрузить логотип", callback_data="mst:logo"))
    kb.row(InlineKeyboardButton(text="Приветствие для клиентов", callback_data="mst:welcome"))
    kb.row(InlineKeyboardButton(text="Мои услуги", callback_data="mst:list"))
    kb.row(InlineKeyboardButton(text="Добавить услугу", callback_data="mst:add"))
    if show_salon_team:
        kb.row(InlineKeyboardButton(text="Команда салона", callback_data="mst:team"))
    return kb.as_markup()


def _short_rub(amount: Decimal) -> str:
    q = amount.quantize(Decimal("0.01"))
    if q == q.to_integral_value():
        return str(int(q))
    return str(q)


def client_goto_services_kb(*, show_policy_button: bool = True) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="Перейти к услугам", callback_data="bk:services"))
    if show_policy_button:
        kb.row(InlineKeyboardButton(text="📄 Политика", url=PRIVACY_POLICY_URL))
    return kb.as_markup()


def client_pdn_consent_kb(
    *,
    policy_url: str | None = None,
    local_dev: bool = False,
) -> InlineKeyboardMarkup:
    url = policy_url or PRIVACY_POLICY_URL
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="✅ Согласен", callback_data="bk:consent_yes"))
    kb.row(InlineKeyboardButton(text="📄 Политика", url=url))
    if local_dev:
        kb.row(
            InlineKeyboardButton(
                text="🔄 Сбросить клиентские данные",
                callback_data="client_reset:ask",
            )
        )
    return kb.as_markup()


def booking_comment_skip_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="Пропустить", callback_data="bk:skip_comment"))
    return kb.as_markup()


def services_keyboard(services: list[Service]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for s in services:
        kb.row(InlineKeyboardButton(text=s.name, callback_data=f"s:{s.id}"))
    return kb.as_markup()


def master_services_paged_kb(
    services: list[Service],
    *,
    page: int,
    per_page: int = 5,
) -> InlineKeyboardMarkup:
    p = paginate(services, page, per_page)
    kb = InlineKeyboardBuilder()
    for s in p.items:
        label = f"{s.name[:28]} · {_short_rub(s.price)} ₽"
        kb.row(InlineKeyboardButton(text=label, callback_data=f"mst:p:{s.id}"))

    nav: list[InlineKeyboardButton] = []
    prev_page = max(1, p.page - 1)
    next_page = min(p.total_pages, p.page + 1)
    nav.append(
        InlineKeyboardButton(
            text="⬅️" if p.page > 1 else " ",
            callback_data=f"services_page:{prev_page}" if p.page > 1 else "noop",
        )
    )
    nav.append(InlineKeyboardButton(text=f"{p.page}/{p.total_pages}", callback_data="noop"))
    nav.append(
        InlineKeyboardButton(
            text="➡️" if p.page < p.total_pages else " ",
            callback_data=f"services_page:{next_page}" if p.page < p.total_pages else "noop",
        )
    )
    if p.total_pages > 1:
        kb.row(*nav)
    kb.row(InlineKeyboardButton(text="Назад", callback_data="mst:home"))
    return kb.as_markup()


def noop_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[])


def dates_keyboard(tz_name: str, days: int = 14) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    tz = ZoneInfo(tz_name)
    today = dt.datetime.now(tz=tz).date()
    for i in range(days):
        d = today + dt.timedelta(days=i)
        label = d.strftime("%d.%m")
        if i == 0:
            label = "Сегодня"
        elif i == 1:
            label = "Завтра"
        kb.add(InlineKeyboardButton(text=label, callback_data=f"d:{d.isoformat()}"))
    kb.adjust(3)
    return kb.as_markup()


def slots_keyboard(slot_starts_utc: list[dt.datetime], tz_name: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    tz = ZoneInfo(tz_name)
    for start in slot_starts_utc[:40]:
        local = start.astimezone(tz)
        kb.add(InlineKeyboardButton(text=local.strftime("%H:%M"), callback_data=f"t:{int(start.timestamp())}"))
    kb.adjust(4)
    return kb.as_markup()


def confirm_keyboard() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="Да", callback_data="c:y"),
        InlineKeyboardButton(text="Нет", callback_data="c:n"),
    )
    kb.row(InlineKeyboardButton(text="Обновить слоты", callback_data="c:refresh"))
    return kb.as_markup()


def subscription_pay_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="Оплатить подписку", callback_data="sub:pay"))
    return kb.as_markup()


def test_reset_confirm_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="✅ Да, сбросить всё", callback_data="test_reset:yes"),
        InlineKeyboardButton(text="Отмена", callback_data="test_reset:no"),
    )
    return kb.as_markup()


def client_reset_confirm_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="✅ Да, сбросить", callback_data="client_reset:yes"),
        InlineKeyboardButton(text="Отмена", callback_data="client_reset:no"),
    )
    return kb.as_markup()


def client_reminder_confirm_kb(appointment_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="Всё в силе, я приду ✅", callback_data=f"rem:ok:{appointment_id}"),
    )
    kb.row(
        InlineKeyboardButton(text="У меня не получится ❌", callback_data=f"rem:no:{appointment_id}"),
    )
    return kb.as_markup()


def master_appointments_filter_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="Сегодня", callback_data="mw:today"),
        InlineKeyboardButton(text="Завтра", callback_data="mw:tomorrow"),
    )
    kb.row(InlineKeyboardButton(text="Дата…", callback_data="mw:pick"))
    return kb.as_markup()


def master_appointment_actions(appointment_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="Написать", callback_data=f"ma:chat:{appointment_id}"),
        InlineKeyboardButton(text="Отменить", callback_data=f"ma:cx:{appointment_id}"),
    )
    return kb.as_markup()


def master_settings_back_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="Назад", callback_data="mst:home"))
    return kb.as_markup()


def master_services_manage_kb(services: list[Service]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for s in services:
        label = f"{s.name[:28]} · {_short_rub(s.price)} ₽"
        kb.row(InlineKeyboardButton(text=label, callback_data=f"mst:p:{s.id}"))
    kb.row(InlineKeyboardButton(text="Назад", callback_data="mst:home"))
    return kb.as_markup()


def master_service_detail_kb(service_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="Название", callback_data=f"mst:e:{service_id}:n"),
        InlineKeyboardButton(text="Минуты", callback_data=f"mst:e:{service_id}:d"),
        InlineKeyboardButton(text="Цена", callback_data=f"mst:e:{service_id}:p"),
    )
    kb.row(InlineKeyboardButton(text="Удалить услугу", callback_data=f"mst:r:{service_id}"))
    kb.row(InlineKeyboardButton(text="К списку услуг", callback_data="mst:list"))
    return kb.as_markup()


def master_service_delete_confirm_kb(service_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="Да, удалить", callback_data=f"mst:y:{service_id}"),
        InlineKeyboardButton(text="Отмена", callback_data=f"mst:p:{service_id}"),
    )
    return kb.as_markup()


def master_export_period_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="Сегодня", callback_data="ma:exp:today"),
        InlineKeyboardButton(text="Завтра", callback_data="ma:exp:tomorrow"),
    )
    kb.row(
        InlineKeyboardButton(text="Эта неделя", callback_data="ma:exp:week"),
        InlineKeyboardButton(text="Этот месяц", callback_data="ma:exp:month"),
    )
    kb.row(
        InlineKeyboardButton(text="Последние 30 дней", callback_data="ma:exp:past30"),
    )
    kb.row(
        InlineKeyboardButton(text="Все записи", callback_data="ma:exp:all"),
    )
    return kb.as_markup()


def master_services_empty_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="Добавить услугу", callback_data="mst:add"))
    kb.row(InlineKeyboardButton(text="Назад", callback_data="mst:home"))
    return kb.as_markup()

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

MASTER_MAIN_MENU_TEXTS: frozenset[str] = frozenset(
    {
        "Мои записи",
        "Подписка",
        "Профиль и услуги",
        "Настройки",
        "Как видит клиент",
        "📊 Выгрузка",
    }
)


def master_main_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Мои записи"), KeyboardButton(text="Подписка")],
            [KeyboardButton(text="Профиль и услуги"), KeyboardButton(text="Настройки")],
            [KeyboardButton(text="📊 Выгрузка"), KeyboardButton(text="Как видит клиент")],
        ],
        resize_keyboard=True,
    )

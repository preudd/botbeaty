from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

MASTER_MAIN_MENU_TEXTS: frozenset[str] = frozenset(
    {
        "Мои записи",
        "Подписка",
        "Профиль и услуги",
        "Настройки",
        "Как видит клиент",
        "📊 Выгрузка",
        "🔄 Сброс для теста",
        "👤 Сброс клиента",
    }
)

TEST_RESET_MENU_TEXT = "🔄 Сброс для теста"
CLIENT_RESET_MENU_TEXT = "👤 Сброс клиента"

SUBSCRIPTION_MENU_TEXT = "Подписка"


def master_expired_kb(*, local_dev: bool = False) -> ReplyKeyboardMarkup:
    rows: list[list[KeyboardButton]] = [[KeyboardButton(text=SUBSCRIPTION_MENU_TEXT)]]
    if local_dev:
        rows.append([
            KeyboardButton(text=CLIENT_RESET_MENU_TEXT),
            KeyboardButton(text=TEST_RESET_MENU_TEXT),
        ])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def master_main_kb(*, local_dev: bool = False) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="Мои записи"), KeyboardButton(text=SUBSCRIPTION_MENU_TEXT)],
        [KeyboardButton(text="Профиль и услуги"), KeyboardButton(text="Настройки")],
        [KeyboardButton(text="📊 Выгрузка"), KeyboardButton(text="Как видит клиент")],
    ]
    if local_dev:
        rows.append([
            KeyboardButton(text=CLIENT_RESET_MENU_TEXT),
            KeyboardButton(text=TEST_RESET_MENU_TEXT),
        ])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)
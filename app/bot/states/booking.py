from aiogram.fsm.state import State, StatesGroup


class BookingStates(StatesGroup):
    client_consent = State()
    client_welcome = State()
    choosing_service = State()
    choosing_date = State()
    choosing_time = State()
    client_name = State()
    client_phone = State()
    client_comment = State()
    confirm = State()

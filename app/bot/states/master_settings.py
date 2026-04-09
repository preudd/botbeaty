from aiogram.fsm.state import State, StatesGroup


class MasterSettingsStates(StatesGroup):
    welcome_text = State()
    logo_upload = State()
    add_name = State()
    add_duration = State()
    add_price = State()
    edit_field = State()

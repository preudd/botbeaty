from aiogram.fsm.state import State, StatesGroup


class MasterRegStates(StatesGroup):
    choosing_mode = State()
    waiting_salon_name = State()
    waiting_slug = State()


class MasterJoinStates(StatesGroup):
    waiting_slug = State()

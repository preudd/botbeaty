from aiogram.fsm.state import State, StatesGroup


class DeleteMeStates(StatesGroup):
    confirm = State()

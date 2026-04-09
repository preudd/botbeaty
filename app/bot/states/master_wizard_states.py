from aiogram.fsm.state import State, StatesGroup


class MasterWizardStates(StatesGroup):
    location_city = State()
    location_address = State()
    contact_instagram = State()
    contact_whatsapp = State()
    contact_vk = State()
    contact_max = State()
    contact_phone_text = State()

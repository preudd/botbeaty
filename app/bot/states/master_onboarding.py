from aiogram.fsm.state import State, StatesGroup


class MasterOnboarding(StatesGroup):
    step_1 = State()  # Имя + формат работы
    step_2 = State()  # Локация (название/город/адрес)
    step_3 = State()  # Часовой пояс
    step_4 = State()  # Напоминания
    step_5 = State()  # Услуги
    step_6 = State()  # Контакты
    step_7 = State()  # Итог / завершение
    editing_field = State()  # ожидаем текст для одного поля
    adding_svc_name = State()
    adding_svc_duration = State()
    adding_svc_price = State()

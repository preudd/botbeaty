from aiogram import Dispatcher

from app.bot.handlers import (
    account_link,
    client_booking,
    common,
    master_onboarding_fsm,
    master_panel,
    master_schedule,
    master_settings,
    master_wizard,
    reminders,
)


def register_handlers(dp: Dispatcher) -> None:
    dp.include_router(common.router)
    dp.include_router(account_link.router)
    dp.include_router(master_onboarding_fsm.router)
    dp.include_router(master_settings.router)
    dp.include_router(master_wizard.router)
    dp.include_router(master_schedule.router)
    dp.include_router(master_panel.router)
    dp.include_router(reminders.router)
    dp.include_router(client_booking.router)

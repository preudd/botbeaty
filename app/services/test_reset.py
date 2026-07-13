"""Сброс данных одного Telegram-пользователя для локального тестирования."""

import logging

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Appointment,
    Master,
    Payment,
    Schedule,
    Service,
    Subscription,
    Salon,
)
from app.core.constants import Channel
from app.repositories.master_repo import MasterRepository
from app.services.client_privacy import delete_client_and_related

log = logging.getLogger(__name__)


async def reset_telegram_user_for_testing(session: AsyncSession, telegram_id: int) -> bool:
    """
    Удаляет профиль клиента и мастера для telegram_id.
    Возвращает True, если что-то было удалено.
    """
    changed = False
    if await delete_client_and_related(session, telegram_id):
        changed = True

    mrepo = MasterRepository(session)
    master = await mrepo.get_by_telegram_id(telegram_id)
    if not master:
        return changed

    master_id = master.id
    salon_id = master.salon_id
    is_owner = master.is_salon_owner
    delete_salon = False
    if is_owner:
        others = await mrepo.list_by_salon(salon_id)
        delete_salon = len(others) == 1 and others[0].id == master_id

    # Явное удаление связей: session.delete(master) в SQLite ставит NULL в schedules.
    await session.execute(delete(Appointment).where(Appointment.master_id == master_id))
    await session.execute(delete(Schedule).where(Schedule.master_id == master_id))
    await session.execute(delete(Subscription).where(Subscription.master_id == master_id))
    await session.execute(delete(Payment).where(Payment.master_id == master_id))
    await session.execute(delete(Service).where(Service.master_id == master_id))
    await session.execute(delete(Master).where(Master.id == master_id))
    changed = True

    if delete_salon:
        await session.execute(delete(Salon).where(Salon.id == salon_id))

    log.warning("test_reset_completed telegram_id=%s", telegram_id)
    return changed


async def reset_vk_user_for_testing(session: AsyncSession, vk_user_id: int) -> bool:
    """Удаляет профиль клиента и мастера для vk_user_id."""
    changed = False
    if await delete_client_and_related(session, vk_user_id, channel=Channel.VK):
        changed = True

    mrepo = MasterRepository(session)
    master = await mrepo.get_by_vk_user_id(vk_user_id)
    if not master:
        return changed

    master_id = master.id
    salon_id = master.salon_id
    is_owner = master.is_salon_owner
    delete_salon = False
    if is_owner:
        others = await mrepo.list_by_salon(salon_id)
        delete_salon = len(others) == 1 and others[0].id == master_id

    await session.execute(delete(Appointment).where(Appointment.master_id == master_id))
    await session.execute(delete(Schedule).where(Schedule.master_id == master_id))
    await session.execute(delete(Subscription).where(Subscription.master_id == master_id))
    await session.execute(delete(Payment).where(Payment.master_id == master_id))
    await session.execute(delete(Service).where(Service.master_id == master_id))
    await session.execute(delete(Master).where(Master.id == master_id))
    changed = True

    if delete_salon:
        await session.execute(delete(Salon).where(Salon.id == salon_id))

    log.warning("test_reset_completed vk_user_id=%s", vk_user_id)
    return changed

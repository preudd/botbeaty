import logging

from aiogram import F, Router
from aiogram.types import CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import Channel
from app.repositories.appointment_repo import AppointmentRepository
from app.services.messenger import client_external_id
from app.services.notification_service import NotificationService
from app.utils.timeutils import utc_now

log = logging.getLogger(__name__)

router = Router(name="reminders")


@router.callback_query(F.data.startswith("rem:"))
async def reminder_response_cb(q: CallbackQuery, session: AsyncSession) -> None:
    parts = (q.data or "").split(":")
    if len(parts) != 3:
        await q.answer()
        return
    action = parts[1]
    try:
        appt_id = int(parts[2])
    except ValueError:
        await q.answer()
        return

    repo = AppointmentRepository(session)
    appt = await repo.get_by_id_loaded(appt_id)
    if not appt or not appt.client or not appt.master or not appt.service:
        await q.answer("Запись не найдена", show_alert=True)
        return
    ext = client_external_id(appt.client, Channel.TELEGRAM)
    if ext != q.from_user.id:
        await q.answer("Нет доступа", show_alert=True)
        return

    now = utc_now()
    if action == "ok":
        appt.client_response = "ok"
        appt.client_responded_at = now
        await q.answer("Отлично, ждём вас!")
        try:
            await q.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        await NotificationService(q.bot).notify_master_client_response(
            appointment=appt,
            response="ok",
            client_username=q.from_user.username,
        )
        return

    if action == "no":
        appt.client_response = "no"
        appt.client_responded_at = now
        await q.answer("Поняли. Передали мастеру.")
        try:
            await q.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        await NotificationService(q.bot).notify_master_client_response(
            appointment=appt,
            response="no",
            client_username=q.from_user.username,
        )
        return

    await q.answer()


from __future__ import annotations

from app.repositories.appointment_repo import AppointmentRepository
from app.services.messenger import client_external_id
from app.services.notification_service import NotificationService
from app.core.constants import Channel
from app.utils.timeutils import utc_now


async def handle_vk_reminder_payload(ctx, bot, payload: str) -> None:
    parts = payload.split(":")
    if len(parts) != 3:
        return
    action = parts[1]
    try:
        appt_id = int(parts[2])
    except ValueError:
        return

    repo = AppointmentRepository(ctx.session)
    appt = await repo.get_by_id_loaded(appt_id)
    if not appt or not appt.client or not appt.master or not appt.service:
        await bot.api.messages.send(peer_id=ctx.peer_id, message="Запись не найдена.", random_id=0)
        return
    ext = client_external_id(appt.client, Channel.VK)
    if ext != ctx.user_id:
        await bot.api.messages.send(peer_id=ctx.peer_id, message="Нет доступа.", random_id=0)
        return

    now = utc_now()
    notifier = NotificationService(vk_api=bot.api)
    if action == "ok":
        appt.client_response = "ok"
        appt.client_responded_at = now
        await bot.api.messages.send(peer_id=ctx.peer_id, message="Отлично, ждём вас!", random_id=0)
        await notifier.notify_master_client_response(
            appointment=appt, response="ok", client_username=appt.client.username,
        )
        return
    if action == "no":
        appt.client_response = "no"
        appt.client_responded_at = now
        await bot.api.messages.send(peer_id=ctx.peer_id, message="Поняли. Передали мастеру.", random_id=0)
        await notifier.notify_master_client_response(
            appointment=appt, response="no", client_username=appt.client.username,
        )

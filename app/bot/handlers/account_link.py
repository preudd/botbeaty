import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import Channel
from app.services.account_linking import bind_channel_to_master, consume_link_code

log = logging.getLogger(__name__)

router = Router(name="account_link")


@router.message(Command("link"))
async def cmd_link_telegram(message: Message, session: AsyncSession, redis) -> None:
    parts = (message.text or "").strip().split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Использование: /link КОД")
        return
    code = parts[1].strip().upper()
    payload = await consume_link_code(redis, code)
    if not payload:
        await message.answer("Код не найден или истёк. Запросите новый в другом мессенджере.")
        return
    if payload.target_channel != Channel.TELEGRAM.value:
        await message.answer("Этот код предназначен для другого канала.")
        return
    ok, msg = await bind_channel_to_master(
        session,
        master_id=payload.master_id,
        target_channel=Channel.TELEGRAM,
        external_id=message.from_user.id,
    )
    await session.commit()
    await message.answer(msg)

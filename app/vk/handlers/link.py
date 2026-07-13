from app.core.config import settings
from app.core.constants import Channel
from app.services.account_linking import bind_channel_to_master, consume_link_code
from app.vk.keyboards.inline import master_main_kb
from app.vk.utils import vk_random_id


async def handle_vk_link_command(ctx, bot, text: str) -> None:
    parts = text.strip().split(maxsplit=1)
    if len(parts) < 2:
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message="Использование: /link КОД",
            random_id=vk_random_id(),
        )
        return
    code = parts[1].strip().upper()
    payload = await consume_link_code(ctx.redis, code)
    if not payload:
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message="Код не найден или истёк. Запросите новый в другом мессенджере.",
            random_id=vk_random_id(),
        )
        return
    if payload.target_channel != Channel.VK.value:
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message="Этот код предназначен для другого канала.",
            random_id=vk_random_id(),
        )
        return
    ok, msg = await bind_channel_to_master(
        ctx.session,
        master_id=payload.master_id,
        target_channel=Channel.VK,
        external_id=ctx.user_id,
    )
    await ctx.fsm.clear(ctx.user_id)
    await bot.api.messages.send(
        peer_id=ctx.peer_id,
        message=msg,
        keyboard=master_main_kb(local_dev=settings.local_dev) if ok else None,
        random_id=vk_random_id(),
    )

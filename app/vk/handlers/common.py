from __future__ import annotations

from app.core.config import settings
from app.services.client_privacy import delete_client_and_related
from app.services.test_reset import reset_vk_user_for_testing
from app.vk.keyboards.inline import empty_kb


async def ask_vk_test_reset(ctx, bot) -> None:
    from app.vk.keyboards.inline import _kb, _cb

    kb = _kb([
        [_cb("Да, сбросить", "test_reset:yes", "negative")],
        [_cb("Отмена", "test_reset:no")],
    ])
    await bot.api.messages.send(
        peer_id=ctx.peer_id,
        message="🔄 Сброс для теста\n\nУдалить профиль мастера и клиента для этого VK-аккаунта?",
        keyboard=kb,
        random_id=0,
    )


async def ask_vk_client_reset(ctx, bot) -> None:
    from app.vk.keyboards.inline import _kb, _cb

    kb = _kb([
        [_cb("Да, сбросить", "client_reset:yes", "negative")],
        [_cb("Отмена", "client_reset:no")],
    ])
    await bot.api.messages.send(
        peer_id=ctx.peer_id,
        message=(
            "👤 Сброс клиентских данных\n\n"
            "Будут удалены согласие ПДн, имя, телефон и записи как клиента."
        ),
        keyboard=kb,
        random_id=0,
    )


async def handle_vk_reset_payload(ctx, bot, payload: str) -> None:
    if payload == "test_reset:ask":
        await ask_vk_test_reset(ctx, bot)
        return
    if payload == "client_reset:ask":
        await ask_vk_client_reset(ctx, bot)
        return
    if payload == "test_reset:yes" and settings.local_dev:
        await ctx.fsm.clear(ctx.user_id)
        changed = await reset_vk_user_for_testing(ctx.session, ctx.user_id)
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message="Сброс выполнен." if changed else "Нечего сбрасывать.",
            keyboard=empty_kb(),
            random_id=0,
        )
        return
    if payload == "test_reset:no":
        await bot.api.messages.send(peer_id=ctx.peer_id, message="Отменено.", random_id=0)
        return
    if payload == "client_reset:yes" and settings.local_dev:
        await ctx.fsm.clear(ctx.user_id)
        deleted = await delete_client_and_related(
            ctx.session, ctx.user_id, channel="vk",
        )
        await bot.api.messages.send(
            peer_id=ctx.peer_id,
            message="Клиентские данные сброшены." if deleted else "Профиля клиента не было.",
            random_id=0,
        )
        return
    if payload == "client_reset:no":
        await bot.api.messages.send(peer_id=ctx.peer_id, message="Отменено.", random_id=0)

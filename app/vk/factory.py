from __future__ import annotations

import logging

from vkbottle import Bot
from vkbottle.bot import Message
from vkbottle.polling import BotPolling

from app.core.config import settings
from app.vk.dispatch import dispatch_vk_message
from app.vk.fsm_storage import VkFsmStorage
from app.vk.middlewares.expired_subscription import VkExpiredSubscriptionGuard

log = logging.getLogger(__name__)


def register_vk_handlers(
    bot: Bot,
    *,
    fsm: VkFsmStorage,
    redis,
    expired_guard: VkExpiredSubscriptionGuard,
) -> None:
    @bot.on.message()
    async def vk_message(message: Message) -> None:
        log.info(
            "vk_message_received peer=%s from=%s text=%r ref=%s",
            message.peer_id,
            message.from_id,
            (message.text or "")[:80],
            getattr(message, "ref", None),
        )
        await dispatch_vk_message(bot, message, redis=redis, fsm=fsm, expired_guard=expired_guard)


def create_vk_bot(redis=None) -> tuple[Bot | None, object | None, VkFsmStorage | None]:
    if not settings.vk_enabled:
        log.info("vk_disabled no_token")
        return None, None, None
    token = settings.vk_group_token.strip()
    polling = BotPolling(group_id=settings.vk_group_id) if settings.vk_group_id else BotPolling()
    bot = Bot(token=token, polling=polling)
    from vkbottle.api import API

    api = API(token=token)
    fsm = VkFsmStorage(redis=redis)
    expired_guard = VkExpiredSubscriptionGuard()
    register_vk_handlers(bot, fsm=fsm, redis=redis, expired_guard=expired_guard)
    log.info("vk_bot_ready longpoll=%s group_id=%s", settings.vk_use_longpoll, settings.vk_group_id)
    return bot, api, fsm

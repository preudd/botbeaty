import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.redis import RedisStorage

from app.bot.handlers import register_handlers
from app.bot.middlewares import (
    ChatProxyMiddleware,
    DbSessionMiddleware,
    ExpiredSubscriptionNotifyMiddleware,
    InjectMiddleware,
    RoleMiddleware,
)
from app.core.config import settings
from app.services.chat_proxy_service import ChatProxyService

log = logging.getLogger(__name__)


def create_bot() -> Bot:
    return Bot(token=settings.bot_token)


def create_dispatcher(redis: object) -> Dispatcher:
    if settings.local_dev:
        storage: MemoryStorage | RedisStorage = MemoryStorage()
        log.info("fsm_storage=memory local_dev=true")
    else:
        storage = RedisStorage.from_url(str(settings.redis_url))
        log.info("fsm_storage=redis url_configured=true")
    dp = Dispatcher(storage=storage)
    chat_proxy = ChatProxyService(redis)
    dp.update.outer_middleware(ChatProxyMiddleware(chat_proxy))
    dp.update.middleware(InjectMiddleware(chat_proxy=chat_proxy, redis=redis))
    dp.update.middleware(DbSessionMiddleware())
    dp.update.middleware(RoleMiddleware())
    dp.update.middleware(ExpiredSubscriptionNotifyMiddleware())
    register_handlers(dp)
    log.info("dispatcher_ready")
    return dp

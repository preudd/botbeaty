import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis

from app.api.routes.health import router as health_router
from app.api.routes.telegram_webhook import create_telegram_router
from app.api.routes.vk_webhook import router as vk_webhook_router
from app.api.routes.yookassa_webhook import router as yookassa_router
from app.bot.factory import create_bot, create_dispatcher
from app.core.config import settings
from app.core.logging_config import setup_logging
from app.db.bootstrap import (
    ensure_sqlite_schema,
    verify_db_connectivity,
    verify_redis_connectivity,
)
from app.db.session import engine
from app.scheduler_setup import setup_scheduler
from app.vk.factory import create_vk_bot

log = logging.getLogger(__name__)


def _make_redis():
    if settings.local_dev:
        import fakeredis.aioredis as fakeredis_aioredis

        return fakeredis_aioredis.FakeRedis(decode_responses=False)
    return Redis.from_url(str(settings.redis_url), decode_responses=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logging.getLogger(__name__).info("starting local_dev=%s sqlite=%s", settings.local_dev, settings.uses_sqlite)

    if settings.uses_sqlite:
        await ensure_sqlite_schema(engine)
    else:
        await verify_db_connectivity(engine)

    redis = _make_redis()
    if not settings.local_dev:
        await verify_redis_connectivity(redis)
    bot = create_bot()
    dp = create_dispatcher(redis)

    vk_bot, vk_api, vk_fsm = create_vk_bot(redis)

    app.state.bot = bot
    app.state.dp = dp
    app.state.redis = redis
    app.state.vk_bot = vk_bot
    app.state.vk_api = vk_api
    app.state.vk_fsm = vk_fsm

    scheduler = setup_scheduler(bot, redis, vk_api=vk_api)
    scheduler.start()
    app.state.scheduler = scheduler

    poll_task: asyncio.Task | None = None
    vk_poll_task: asyncio.Task | None = None

    if settings.use_polling:
        try:
            await bot.delete_webhook(drop_pending_updates=False)
        except Exception:
            log.warning(
                "delete_webhook_failed — polling всё равно запускается "
                "(проверьте VPN / доступ к api.telegram.org)",
                exc_info=True,
            )
        poll_task = asyncio.create_task(dp.start_polling(bot))
        log.info("polling_started")

    if vk_bot is not None and settings.vk_use_longpoll:
        # vkbottle маршрутизирует события через LoopWrapper — нужен текущий loop uvicorn.
        vk_bot.loop_wrapper.loop = asyncio.get_running_loop()
        vk_poll_task = asyncio.create_task(vk_bot.run_polling())
        log.info("vk_longpoll_started group_id=%s", settings.vk_group_id)
    elif not settings.use_polling:
        wh = f"{settings.webhook_base_url.rstrip('/')}{settings.webhook_path}"
        await bot.set_webhook(
            url=wh,
            secret_token=settings.webhook_secret,
            drop_pending_updates=True,
        )
        log.info("webhook_set url=%s", wh)

    try:
        yield
    finally:
        if poll_task:
            poll_task.cancel()
            try:
                await poll_task
            except asyncio.CancelledError:
                pass
        if vk_poll_task:
            vk_poll_task.cancel()
            try:
                await vk_poll_task
            except asyncio.CancelledError:
                pass
        scheduler.shutdown(wait=False)
        await bot.delete_webhook(drop_pending_updates=True)
        try:
            await redis.aclose()
        except Exception:
            log.debug("redis_close", exc_info=True)
        await bot.session.close()
        log.info("shutdown_complete")


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, lifespan=lifespan)

    app.include_router(health_router)
    app.include_router(create_telegram_router(settings.webhook_path))
    app.include_router(yookassa_router)
    if settings.vk_enabled:
        app.include_router(vk_webhook_router)

    return app


app = create_app()

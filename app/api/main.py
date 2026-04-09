import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis

from app.api.routes.health import router as health_router
from app.api.routes.telegram_webhook import create_telegram_router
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

    app.state.bot = bot
    app.state.dp = dp
    app.state.redis = redis

    scheduler = setup_scheduler(bot, redis)
    scheduler.start()
    app.state.scheduler = scheduler

    poll_task: asyncio.Task | None = None
    if settings.use_polling:
        await bot.delete_webhook(drop_pending_updates=False)
        poll_task = asyncio.create_task(dp.start_polling(bot))
        log.info("polling_started")
    else:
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

    return app


app = create_app()

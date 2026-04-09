import hmac
import logging

from aiogram.types import Update
from fastapi import APIRouter, HTTPException, Request

from app.core.config import settings

log = logging.getLogger(__name__)


def create_telegram_router(webhook_path: str) -> APIRouter:
    r = APIRouter(tags=["telegram"])

    @r.post(webhook_path)
    async def telegram_webhook(request: Request) -> dict[str, bool]:
        if not settings.webhook_secret:
            raise HTTPException(status_code=503, detail="Webhook secret not configured")
        secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token") or ""
        if not hmac.compare_digest(secret, settings.webhook_secret):
            log.warning("telegram_webhook_bad_secret ip=%s", request.client.host if request.client else "?")
            raise HTTPException(status_code=403)

        bot = request.app.state.bot
        dp = request.app.state.dp

        try:
            data = await request.json()
        except Exception:
            raise HTTPException(status_code=400)

        update = Update.model_validate(data)
        await dp.feed_update(bot, update)
        return {"ok": True}

    return r

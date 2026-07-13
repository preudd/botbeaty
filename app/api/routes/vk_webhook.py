import json
import logging

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from vkbottle.bot import MessageEvent

from app.core.config import settings
from app.vk.dispatch import dispatch_vk_message
from app.vk.middlewares.expired_subscription import VkExpiredSubscriptionGuard

log = logging.getLogger(__name__)

router = APIRouter(tags=["vk"])


def _verify_vk_signature(body: bytes, signature: str | None) -> bool:
    import hashlib
    import hmac

    secret = (settings.vk_secret or "").strip()
    if not secret or not signature:
        return not secret
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


@router.post(settings.vk_webhook_path, response_model=None)
async def vk_webhook(request: Request) -> Response:
    if not settings.vk_enabled:
        raise HTTPException(status_code=503, detail="VK not configured")

    body = await request.body()
    sig = request.headers.get("X-VK-Signature")
    if settings.vk_secret and not _verify_vk_signature(body, sig):
        raise HTTPException(status_code=403, detail="Invalid signature")

    try:
        data = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON") from exc

    if data.get("type") == "confirmation":
        return PlainTextResponse(settings.vk_confirmation_token or "ok")

    if data.get("type") != "message_new":
        return PlainTextResponse("ok")

    vk_bot = getattr(request.app.state, "vk_bot", None)
    redis = getattr(request.app.state, "redis", None)
    fsm = getattr(request.app.state, "vk_fsm", None)
    if vk_bot is None or redis is None or fsm is None:
        return PlainTextResponse("ok")

    msg = data.get("object", {}).get("message", data.get("object", {}))
    event = MessageEvent(
        peer_id=int(msg.get("peer_id") or msg.get("from_id") or 0),
        from_id=int(msg.get("from_id") or 0),
        text=msg.get("text"),
        payload=msg.get("payload"),
    )
    if msg.get("ref"):
        event.ref = str(msg["ref"])
    guard = VkExpiredSubscriptionGuard()
    await dispatch_vk_message(vk_bot, event, redis=redis, fsm=fsm, expired_guard=guard)
    return PlainTextResponse("ok")

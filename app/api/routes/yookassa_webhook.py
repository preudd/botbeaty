import asyncio
import hmac
import logging
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from yookassa import Payment as YkPayment

from app.core.config import settings
from app.repositories.master_repo import MasterRepository
from app.db.session import async_session_factory
from app.services.notification_service import NotificationService
from app.services.payment_processor import process_yookassa_payment_succeeded
from app.services.subscription_plans import get_plan
from app.services.yookassa_service import YooKassaService
from app.utils.money import format_money_rub

log = logging.getLogger(__name__)

router = APIRouter(tags=["yookassa"])
security = HTTPBasic(auto_error=False)


@router.post("/payments/yookassa")
async def yookassa_webhook(
    request: Request,
    credentials: HTTPBasicCredentials | None = Depends(security),
) -> dict[str, str]:
    if not settings.yookassa_shop_id or not settings.yookassa_secret_key:
        raise HTTPException(status_code=503, detail="YooKassa not configured")

    if (
        credentials is None
        or not hmac.compare_digest(credentials.username, settings.yookassa_shop_id)
        or not hmac.compare_digest(credentials.password, settings.yookassa_secret_key)
    ):
        log.warning("yookassa_webhook_bad_auth ip=%s", request.client.host if request.client else "?")
        raise HTTPException(status_code=401)

    body = await request.json()
    obj = YooKassaService.parse_webhook_payment_object(body)
    if not obj:
        return {"status": "ignored"}

    metadata = obj.get("metadata") or {}
    master_id_raw = metadata.get("master_id")
    plan_type = str(metadata.get("plan_type") or "solo")
    # salon_id optional; reserved for multi-tenant accounting
    if not master_id_raw:
        log.warning("yookassa_webhook_no_master metadata=%s", metadata)
        return {"status": "ignored"}

    try:
        master_id = int(master_id_raw)
    except (TypeError, ValueError):
        return {"status": "ignored"}

    amount = Decimal(str(obj.get("amount", {}).get("value", "0")))
    payment_id = str(obj.get("id", ""))
    if not payment_id:
        return {"status": "ignored"}

    try:
        remote = await asyncio.to_thread(YkPayment.find_one, payment_id)
    except Exception:
        log.exception("yookassa_fetch_payment_failed payment_id=%s", payment_id)
        raise HTTPException(status_code=502, detail="yookassa_unavailable")

    if remote.status != "succeeded":
        log.warning(
            "yookassa_verify_bad_status payment_id=%s status=%s",
            payment_id,
            remote.status,
        )
        return {"status": "ignored"}

    api_amount = Decimal(str(remote.amount.value)).quantize(Decimal("0.01"))
    if api_amount != amount.quantize(Decimal("0.01")):
        log.warning(
            "yookassa_verify_amount_mismatch payment_id=%s webhook=%s api=%s",
            payment_id,
            amount,
            api_amount,
        )
        return {"status": "ignored"}

    am = dict(remote.metadata or {})
    if str(am.get("master_id", "")) != str(master_id):
        log.warning(
            "yookassa_verify_metadata_master payment_id=%s webhook=%s api=%s",
            payment_id,
            master_id,
            am.get("master_id"),
        )
        return {"status": "ignored"}
    api_plan = str(am.get("plan_type", "solo"))
    if api_plan != plan_type:
        log.warning(
            "yookassa_verify_metadata_plan payment_id=%s webhook=%s api=%s",
            payment_id,
            plan_type,
            api_plan,
        )
        return {"status": "ignored"}

    plan = get_plan(plan_type)
    promo = str(am.get("promo", "")).lower() in ("1", "true", "yes")
    raw_amt = am.get("amount_rub")
    if raw_amt:
        expected_amount_rub = Decimal(str(raw_amt)).quantize(Decimal("0.01"))
    else:
        expected_amount_rub = plan.price_rub.quantize(Decimal("0.01"))
    if promo and not raw_amt:
        log.warning("yookassa_promo_without_amount payment_id=%s", payment_id)
        return {"status": "ignored"}
    plan_price = plan.price_rub.quantize(Decimal("0.01"))
    if not promo and expected_amount_rub != plan_price:
        log.warning(
            "yookassa_verify_amount_not_plan payment_id=%s expected_meta=%s plan=%s",
            payment_id,
            expected_amount_rub,
            plan_price,
        )
        return {"status": "ignored"}

    applied = None
    async with async_session_factory() as session:
        try:
            applied = await process_yookassa_payment_succeeded(
                session,
                yookassa_payment_id=payment_id,
                amount=amount,
                master_id=master_id,
                plan_type=plan_type,
                expected_amount_rub=expected_amount_rub,
            )
            await session.commit()
        except Exception:
            await session.rollback()
            log.exception("yookassa_process_failed")
            raise

    if applied:
        async with async_session_factory() as session:
            master = await MasterRepository(session).get_by_id(applied.master_id)
        if master:
            vk_api = getattr(request.app.state, "vk_api", None)
            notifier = NotificationService(request.app.state.bot, vk_api=vk_api)
            await notifier.notify_master_subscription_paid(
                master=master,
                plan_title=applied.plan_title,
                expires_at=applied.expires_at_utc,
                amount_rub=format_money_rub(applied.amount_rub),
            )

    return {"status": "ok"}

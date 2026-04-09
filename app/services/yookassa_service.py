import logging
import uuid
from decimal import Decimal
from typing import Any

from yookassa import Configuration, Payment

from app.core.config import settings
from app.services.subscription_plans import get_plan

log = logging.getLogger(__name__)

class YooKassaService:
    def __init__(self) -> None:
        if settings.yookassa_shop_id and settings.yookassa_secret_key:
            Configuration.configure(settings.yookassa_shop_id, settings.yookassa_secret_key)

    def is_configured(self) -> bool:
        return bool(settings.yookassa_shop_id and settings.yookassa_secret_key)

    def create_subscription_payment(self, master_id: int, salon_id: int, plan_type: str) -> tuple[str, str]:
        if not self.is_configured():
            raise RuntimeError("yookassa_not_configured")
        plan = get_plan(plan_type)
        amount = plan.price_rub.quantize(Decimal("0.01"))
        payload: dict[str, Any] = {
            "amount": {"value": str(amount), "currency": settings.subscription_currency},
            "confirmation": {"type": "redirect", "return_url": settings.yookassa_return_url},
            "capture": True,
            "description": f"Продление подписки: {plan.title}",
            "metadata": {
                "master_id": str(master_id),
                "salon_id": str(salon_id),
                "plan_type": plan.plan_type,
                "amount_rub": str(amount),
                "promo": "0",
            },
        }
        idempotency_key = str(uuid.uuid4())
        payment = Payment.create(payload, idempotency_key)
        url = payment.confirmation.confirmation_url  # type: ignore[union-attr]
        log.info("yookassa_payment_created payment_id=%s master_id=%s", payment.id, master_id)
        return url, payment.id

    @staticmethod
    def parse_webhook_payment_object(body: dict[str, Any]) -> dict[str, Any] | None:
        obj = body.get("object")
        if not isinstance(obj, dict):
            return None
        if body.get("event") != "payment.succeeded":
            return None
        return obj

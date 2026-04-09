import datetime as dt
import logging
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import PaymentStatus
from app.models import Payment
from app.repositories.master_repo import MasterRepository
from app.repositories.payment_repo import PaymentRepository
from app.services.subscription_plans import get_plan
from app.services.subscription_service import SubscriptionService

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class YookassaPaymentApplied:
    """Данные для уведомления мастера в Telegram после успешного платежа."""

    master_telegram_id: int
    plan_title: str
    expires_at_utc: dt.datetime
    amount_rub: Decimal


async def process_yookassa_payment_succeeded(
    session: AsyncSession,
    *,
    yookassa_payment_id: str,
    amount: Decimal,
    master_id: int,
    plan_type: str,
    expected_amount_rub: Decimal,
) -> YookassaPaymentApplied | None:
    """
    Идемпотентно продлевает подписку. Возвращает объект для уведомления или None
    (дубликат, неверная сумма и т.д.).
    """
    repo = PaymentRepository(session)
    existing = await repo.get_by_yookassa_id(yookassa_payment_id)
    if existing:
        log.info(
            "payment_event metric=duplicate_skip payment_id=%s master_id=%s stage=pre_insert",
            yookassa_payment_id,
            master_id,
        )
        return None

    plan = get_plan(plan_type)
    exp = expected_amount_rub.quantize(Decimal("0.01"))
    got = amount.quantize(Decimal("0.01"))
    if got != exp:
        log.warning(
            "payment_amount_mismatch payment_id=%s master_id=%s expected=%s got=%s",
            yookassa_payment_id,
            master_id,
            exp,
            got,
        )
        return None

    payment = Payment(
        master_id=master_id,
        payment_id=yookassa_payment_id,
        amount=amount,
        status=PaymentStatus.SUCCEEDED.value,
    )
    session.add(payment)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        log.warning(
            "payment_event metric=duplicate_skip payment_id=%s master_id=%s stage=integrity",
            yookassa_payment_id,
            master_id,
        )
        return None

    sub = await SubscriptionService(session).extend_paid(master_id, plan_type)
    master = await MasterRepository(session).get_by_id(master_id)
    if not master:
        log.error("payment_master_missing payment_id=%s master_id=%s", yookassa_payment_id, master_id)
        return None

    log.info("payment_applied payment_id=%s master_id=%s", yookassa_payment_id, master_id)
    return YookassaPaymentApplied(
        master_telegram_id=master.telegram_id,
        plan_title=plan.title,
        expires_at_utc=sub.expires_at,
        amount_rub=amount,
    )

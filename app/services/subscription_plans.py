from dataclasses import dataclass
from decimal import Decimal

from app.core.constants import PlanType


@dataclass(frozen=True)
class Plan:
    plan_type: str
    title: str
    price_rub: Decimal
    max_masters: int


PLANS: dict[str, Plan] = {
    PlanType.SOLO.value: Plan(
        plan_type=PlanType.SOLO.value,
        title="Один мастер",
        price_rub=Decimal("300.00"),
        max_masters=1,
    ),
    PlanType.SMALL_SALON.value: Plan(
        plan_type=PlanType.SMALL_SALON.value,
        title="Салон до 5 мастеров",
        price_rub=Decimal("600.00"),
        max_masters=5,
    ),
    PlanType.BIG_SALON.value: Plan(
        plan_type=PlanType.BIG_SALON.value,
        title="Салон 5+ мастеров",
        price_rub=Decimal("600.00"),
        max_masters=9999,
    ),
}


def get_plan(plan_type: str) -> Plan:
    return PLANS.get(plan_type) or PLANS[PlanType.SOLO.value]


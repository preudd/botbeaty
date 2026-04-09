from datetime import datetime
from typing import TYPE_CHECKING

from decimal import Decimal

from sqlalchemy import ForeignKey, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import SubscriptionStatus
from app.db.base import Base
from app.db.types import TZDateTime

if TYPE_CHECKING:
    from app.models.master import Master


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    master_id: Mapped[int] = mapped_column(ForeignKey("masters.id", ondelete="CASCADE"))
    plan_type: Mapped[str] = mapped_column(String(32), default="solo")
    max_masters: Mapped[int] = mapped_column(Integer(), default=1)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"))
    status: Mapped[str] = mapped_column(
        String(32),
        server_default=SubscriptionStatus.TRIAL.value,
    )
    expires_at: Mapped[datetime] = mapped_column(TZDateTime())
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime(), server_default=func.now()
    )

    master: Mapped["Master"] = relationship("Master", back_populates="subscriptions")

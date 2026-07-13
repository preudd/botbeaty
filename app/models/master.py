from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import TZDateTime

if TYPE_CHECKING:
    from app.models.appointment import Appointment
    from app.models.schedule import Schedule
    from app.models.service import Service
    from app.models.subscription import Subscription
    from app.models.salon import Salon


class Master(Base):
    __tablename__ = "masters"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    telegram_id: Mapped[int | None] = mapped_column(BigInteger(), unique=True, index=True, nullable=True)
    vk_user_id: Mapped[int | None] = mapped_column(BigInteger(), unique=True, index=True, nullable=True)
    name: Mapped[str] = mapped_column(String(255))
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    salon_id: Mapped[int] = mapped_column(ForeignKey("salons.id", ondelete="RESTRICT"), index=True)
    is_salon_owner: Mapped[bool] = mapped_column(Boolean, default=False)
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Moscow")
    logo_telegram_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    logo_vk_attachment: Mapped[str | None] = mapped_column(String(512), nullable=True)
    reminders_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    instagram: Mapped[str | None] = mapped_column(String(64), nullable=True)
    vk: Mapped[str | None] = mapped_column(String(64), nullable=True)
    email: Mapped[str | None] = mapped_column(String(128), nullable=True)
    whatsapp: Mapped[str | None] = mapped_column(String(64), nullable=True)
    contacts_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_welcome_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime(), server_default=func.now()
    )

    salon: Mapped["Salon"] = relationship(back_populates="masters")
    services: Mapped[list["Service"]] = relationship(back_populates="master")
    schedules: Mapped[list["Schedule"]] = relationship(back_populates="master")
    appointments: Mapped[list["Appointment"]] = relationship(back_populates="master")
    subscriptions: Mapped[list["Subscription"]] = relationship(back_populates="master")

    @property
    def logo_file_id(self) -> str | None:
        """Обратная совместимость с кодом Telegram."""
        return self.logo_telegram_file_id

    @logo_file_id.setter
    def logo_file_id(self, value: str | None) -> None:
        self.logo_telegram_file_id = value

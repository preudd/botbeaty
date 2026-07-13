from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import AppointmentStatus
from app.db.base import Base
from app.db.types import TZDateTime


class Appointment(Base):
    __tablename__ = "appointments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    master_id: Mapped[int] = mapped_column(ForeignKey("masters.id", ondelete="CASCADE"), index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"))
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id", ondelete="RESTRICT"))
    start_time: Mapped[datetime] = mapped_column(TZDateTime(), index=True)
    end_time: Mapped[datetime] = mapped_column(TZDateTime())
    status: Mapped[str] = mapped_column(
        String(32),
        server_default=AppointmentStatus.BOOKED.value,
        index=True,
    )
    source_channel: Mapped[str | None] = mapped_column(String(16), nullable=True)
    reminded_at_24h: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    reminded_at_2h: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    client_response: Mapped[str | None] = mapped_column(String(16), nullable=True)
    client_responded_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    client_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime(), server_default=func.now()
    )

    master = relationship("Master", back_populates="appointments")
    client = relationship("Client", back_populates="appointments")
    service = relationship("Service", back_populates="appointments")

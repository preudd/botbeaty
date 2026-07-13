from sqlalchemy import BigInteger, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class ClientIdentity(Base):
    __tablename__ = "client_identities"
    __table_args__ = (
        UniqueConstraint("channel", "external_id", name="uq_client_identity_channel_ext"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    client_id: Mapped[int] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), index=True,
    )
    channel: Mapped[str] = mapped_column(String(16), index=True)
    external_id: Mapped[int] = mapped_column(BigInteger(), index=True)

    client = relationship("Client", back_populates="identities")

"""master profile fields (location/contacts/reminders)

Revision ID: 0007
Revises: 0006
Create Date: 2026-03-30

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: Union[str, None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("salons") as batch_op:
        batch_op.add_column(sa.Column("city", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("address", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("is_online", sa.Boolean(), server_default=sa.text("false"), nullable=False))

    with op.batch_alter_table("masters") as batch_op:
        batch_op.add_column(sa.Column("reminders_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False))
        batch_op.add_column(sa.Column("phone", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("instagram", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("vk", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("email", sa.String(length=128), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("masters") as batch_op:
        batch_op.drop_column("email")
        batch_op.drop_column("vk")
        batch_op.drop_column("instagram")
        batch_op.drop_column("phone")
        batch_op.drop_column("reminders_enabled")

    with op.batch_alter_table("salons") as batch_op:
        batch_op.drop_column("is_online")
        batch_op.drop_column("address")
        batch_op.drop_column("city")


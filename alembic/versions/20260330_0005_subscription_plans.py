"""subscription plans

Revision ID: 0005
Revises: 0004
Create Date: 2026-03-30

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("subscriptions") as batch_op:
        batch_op.add_column(sa.Column("plan_type", sa.String(length=32), server_default="solo", nullable=False))
        batch_op.add_column(sa.Column("max_masters", sa.Integer(), server_default="1", nullable=False))
        batch_op.add_column(sa.Column("price", sa.Numeric(12, 2), server_default="0", nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("subscriptions") as batch_op:
        batch_op.drop_column("price")
        batch_op.drop_column("max_masters")
        batch_op.drop_column("plan_type")


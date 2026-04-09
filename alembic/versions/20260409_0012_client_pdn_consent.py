"""client PDn consent (152-FZ)

Revision ID: 0012
Revises: 0011
Create Date: 2026-04-09

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: Union[str, None] = "0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("clients") as batch_op:
        batch_op.add_column(
            sa.Column(
                "pdn_consent",
                sa.Boolean(),
                server_default=sa.text("false"),
                nullable=False,
            ),
        )
        batch_op.add_column(
            sa.Column("pdn_consent_at", sa.DateTime(timezone=True), nullable=True),
        )


def downgrade() -> None:
    with op.batch_alter_table("clients") as batch_op:
        batch_op.drop_column("pdn_consent_at")
        batch_op.drop_column("pdn_consent")

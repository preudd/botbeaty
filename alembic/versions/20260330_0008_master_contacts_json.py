"""master contacts json

Revision ID: 0008
Revises: 0007
Create Date: 2026-03-30

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: Union[str, None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("masters") as batch_op:
        batch_op.add_column(sa.Column("whatsapp", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("contacts_json", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("masters") as batch_op:
        batch_op.drop_column("contacts_json")
        batch_op.drop_column("whatsapp")


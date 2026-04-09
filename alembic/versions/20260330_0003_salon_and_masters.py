"""salon org: solo / multi masters

Revision ID: 0003
Revises: 0002
Create Date: 2026-03-30

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "salons",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("invite_token", sa.String(length=32), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_salons_invite_token", "salons", ["invite_token"], unique=True)

    with op.batch_alter_table("masters") as batch_op:
        batch_op.add_column(sa.Column("salon_id", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "is_salon_owner",
                sa.Boolean(),
                server_default=sa.text("true"),
                nullable=True,
            ),
        )

    conn = op.get_bind()
    is_pg = conn.dialect.name == "postgresql"
    rows = conn.execute(sa.text("SELECT id, name FROM masters")).fetchall()
    for mid, mname in rows:
        display = (mname or "Мастер")[:255]
        if is_pg:
            sid = conn.execute(
                sa.text(
                    "INSERT INTO salons (mode, name, invite_token, created_at) "
                    "VALUES ('solo', :name, NULL, CURRENT_TIMESTAMP) RETURNING id"
                ),
                {"name": display},
            ).scalar_one()
        else:
            conn.execute(
                sa.text(
                    "INSERT INTO salons (mode, name, invite_token, created_at) "
                    "VALUES ('solo', :name, NULL, CURRENT_TIMESTAMP)"
                ),
                {"name": display},
            )
            sid = conn.execute(sa.text("SELECT last_insert_rowid()")).scalar_one()
        conn.execute(
            sa.text("UPDATE masters SET salon_id = :sid, is_salon_owner = true WHERE id = :mid"),
            {"sid": sid, "mid": mid},
        )

    with op.batch_alter_table("masters") as batch_op:
        batch_op.alter_column("salon_id", nullable=False)
        batch_op.alter_column(
            "is_salon_owner",
            nullable=False,
            server_default=sa.text("false"),
        )
        batch_op.create_foreign_key(
            "fk_masters_salon_id",
            "salons",
            ["salon_id"],
            ["id"],
            ondelete="RESTRICT",
        )


def downgrade() -> None:
    with op.batch_alter_table("masters") as batch_op:
        batch_op.drop_constraint("fk_masters_salon_id", type_="foreignkey")
        batch_op.drop_column("is_salon_owner")
        batch_op.drop_column("salon_id")
    op.drop_index("ix_salons_invite_token", table_name="salons")
    op.drop_table("salons")

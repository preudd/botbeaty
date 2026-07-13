"""multi-channel: client_identities, master vk, source_channel

Revision ID: 0013
Revises: 0012
Create Date: 2026-06-11

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: Union[str, None] = "0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "client_identities",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("client_id", sa.Integer(), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("external_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("channel", "external_id", name="uq_client_identity_channel_ext"),
    )
    op.create_index("ix_client_identities_client_id", "client_identities", ["client_id"])
    op.create_index("ix_client_identities_channel_ext", "client_identities", ["channel", "external_id"])

    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, telegram_id FROM clients WHERE telegram_id IS NOT NULL")).fetchall()
    for client_id, telegram_id in rows:
        conn.execute(
            sa.text(
                "INSERT INTO client_identities (client_id, channel, external_id) "
                "VALUES (:cid, 'telegram', :eid)"
            ),
            {"cid": client_id, "eid": telegram_id},
        )

    with op.batch_alter_table("clients") as batch_op:
        batch_op.drop_index("ix_clients_telegram_id")
        batch_op.drop_column("telegram_id")

    with op.batch_alter_table("masters") as batch_op:
        batch_op.add_column(sa.Column("vk_user_id", sa.BigInteger(), nullable=True))
        batch_op.add_column(sa.Column("logo_vk_attachment", sa.String(length=512), nullable=True))
        batch_op.add_column(
            sa.Column("logo_telegram_file_id", sa.String(length=255), nullable=True),
        )

    conn.execute(
        sa.text(
            "UPDATE masters SET logo_telegram_file_id = logo_file_id WHERE logo_file_id IS NOT NULL"
        ),
    )

    with op.batch_alter_table("masters") as batch_op:
        batch_op.drop_column("logo_file_id")
        batch_op.alter_column("telegram_id", existing_type=sa.BigInteger(), nullable=True)
        batch_op.create_index("ix_masters_vk_user_id", ["vk_user_id"], unique=True)

    with op.batch_alter_table("appointments") as batch_op:
        batch_op.add_column(sa.Column("source_channel", sa.String(length=16), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("appointments") as batch_op:
        batch_op.drop_column("source_channel")

    with op.batch_alter_table("masters") as batch_op:
        batch_op.add_column(sa.Column("logo_file_id", sa.String(length=255), nullable=True))
        batch_op.drop_index("ix_masters_vk_user_id")
        batch_op.drop_column("logo_vk_attachment")
        batch_op.drop_column("logo_telegram_file_id")
        batch_op.alter_column("telegram_id", existing_type=sa.BigInteger(), nullable=False)

    conn = op.get_bind()
    conn.execute(
        sa.text(
            "UPDATE masters SET logo_file_id = logo_telegram_file_id "
            "WHERE logo_telegram_file_id IS NOT NULL"
        ),
    )

    with op.batch_alter_table("clients") as batch_op:
        batch_op.add_column(sa.Column("telegram_id", sa.BigInteger(), nullable=True))
        batch_op.create_index("ix_clients_telegram_id", ["telegram_id"], unique=True)

    rows = conn.execute(
        sa.text(
            "SELECT client_id, external_id FROM client_identities WHERE channel = 'telegram'"
        ),
    ).fetchall()
    for client_id, external_id in rows:
        conn.execute(
            sa.text("UPDATE clients SET telegram_id = :eid WHERE id = :cid"),
            {"cid": client_id, "eid": external_id},
        )

    op.drop_index("ix_client_identities_channel_ext", table_name="client_identities")
    op.drop_index("ix_client_identities_client_id", table_name="client_identities")
    op.drop_table("client_identities")

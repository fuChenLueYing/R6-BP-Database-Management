"""add tactic sample and win-loss outcomes

Revision ID: e31a7c9d4f20
Revises: d27b65e1c4a9
Create Date: 2026-11-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e31a7c9d4f20"
down_revision: str | None = "d27b65e1c4a9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("tactic_records") as batch_op:
        batch_op.add_column(
            sa.Column(
                "sample_count",
                sa.Integer(),
                nullable=False,
                server_default="1",
            )
        )
        batch_op.add_column(sa.Column("win_count", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("loss_count", sa.Integer(), nullable=True))
    with op.batch_alter_table("tactic_records") as batch_op:
        batch_op.alter_column(
            "sample_count",
            server_default=None,
            existing_type=sa.Integer(),
            existing_nullable=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("tactic_records") as batch_op:
        batch_op.drop_column("loss_count")
        batch_op.drop_column("win_count")
        batch_op.drop_column("sample_count")

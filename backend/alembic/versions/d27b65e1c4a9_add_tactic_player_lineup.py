"""add optional player mapping to tactic records

Revision ID: d27b65e1c4a9
Revises: c7d8e9f0a1b2
Create Date: 2026-11-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d27b65e1c4a9"
down_revision: str | None = "c7d8e9f0a1b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("tactic_records") as batch_op:
        batch_op.add_column(sa.Column("player_lineup", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("tactic_records") as batch_op:
        batch_op.drop_column("player_lineup")

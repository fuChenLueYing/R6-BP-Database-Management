"""serialize active manual override claims

Revision ID: b16c0a1d7e42
Revises: a71f3c2d9b10
Create Date: 2026-11-25
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b16c0a1d7e42"
down_revision: str | None = "a71f3c2d9b10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "uq_manual_overrides_active_target_field",
        "manual_overrides",
        ["target_table", "target_id", "field_name"],
        unique=True,
        sqlite_where=sa.text("status IN ('needs_review', 'verified')"),
        postgresql_where=sa.text("status IN ('needs_review', 'verified')"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_manual_overrides_active_target_field",
        table_name="manual_overrides",
    )

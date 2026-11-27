"""add admin role and root password setup state

Revision ID: c7d8e9f0a1b2
Revises: b16c0a1d7e42
Create Date: 2026-11-25 21:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7d8e9f0a1b2"
down_revision: str | None = "b16c0a1d7e42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "password_setup_required",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table(
        "users",
        schema=None,
        naming_convention={"ck": "ck_%(table_name)s_%(constraint_name)s"},
    ) as batch_op:
        batch_op.create_check_constraint(
            "users_role_allowed",
            "role IN ('admin', 'analyst', 'guest')",
        )

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.alter_column(
            "password_setup_required",
            server_default=None,
            existing_type=sa.Boolean(),
            existing_nullable=False,
        )


def downgrade() -> None:
    connection = op.get_bind()
    root_state = connection.execute(
        sa.text(
            "SELECT password_setup_required FROM users "
            "WHERE username = 'root'"
        )
    ).first()
    if root_state is not None and bool(root_state[0]):
        raise RuntimeError(
            "Cannot downgrade before root completes first-use password binding; "
            "restore the pre-upgrade backup instead."
        )

    with op.batch_alter_table(
        "users",
        schema=None,
        naming_convention={"ck": "ck_%(table_name)s_%(constraint_name)s"},
    ) as batch_op:
        batch_op.drop_constraint("users_role_allowed", type_="check")

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_column("revoked_at")
        batch_op.drop_column("password_setup_required")

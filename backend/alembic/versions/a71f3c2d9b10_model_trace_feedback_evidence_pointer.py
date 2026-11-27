"""add model trace, feedback binding, evidence cutoff and pointer uniqueness

Revision ID: a71f3c2d9b10
Revises: 94caaea76f51
Create Date: 2026-11-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a71f3c2d9b10"
down_revision: str | None = "94caaea76f51"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("model_releases") as batch:
        batch.add_column(
            sa.Column(
                "model_type",
                sa.String(length=50),
                nullable=False,
                server_default="unknown",
            )
        )
    op.execute(
        """
        UPDATE model_releases
        SET model_type = (
            SELECT model_runs.model_type
            FROM model_runs
            WHERE model_runs.id = model_releases.model_run_id
        )
        WHERE model_type = 'unknown'
        """
    )
    op.create_index("ix_model_releases_model_type", "model_releases", ["model_type"])
    op.create_index(
        "uq_model_releases_production_by_type",
        "model_releases",
        ["model_type"],
        unique=True,
        sqlite_where=sa.text("is_production_pointer = 1"),
        postgresql_where=sa.text("is_production_pointer"),
    )

    with op.batch_alter_table("feedback_events") as batch:
        batch.add_column(sa.Column("original_value_json", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("rules_version", sa.String(length=80), nullable=True))
        batch.add_column(sa.Column("source_snapshot_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_feedback_events_source_snapshot_id_source_snapshots",
            "source_snapshots",
            ["source_snapshot_id"],
            ["id"],
        )
    op.execute(
        """
        UPDATE feedback_events
        SET rules_version = (
                SELECT predictions.rules_version
                FROM predictions
                WHERE predictions.id = feedback_events.prediction_id
            ),
            source_snapshot_id = (
                SELECT predictions.data_snapshot_id
                FROM predictions
                WHERE predictions.id = feedback_events.prediction_id
            )
        """
    )

    with op.batch_alter_table("tactic_evidence") as batch:
        batch.add_column(sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("source_snapshot_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_tactic_evidence_source_snapshot_id_source_snapshots",
            "source_snapshots",
            ["source_snapshot_id"],
            ["id"],
        )
    op.execute(
        """
        UPDATE tactic_evidence
        SET source_snapshot_id = (
                SELECT tactic_records.source_snapshot_id
                FROM tactic_records
                WHERE tactic_records.id = tactic_evidence.tactic_record_id
            ),
            observed_at = (
                SELECT source_snapshots.as_of_time
                FROM tactic_records
                JOIN source_snapshots
                  ON source_snapshots.id = tactic_records.source_snapshot_id
                WHERE tactic_records.id = tactic_evidence.tactic_record_id
            )
        """
    )
    op.create_index(
        "ix_tactic_evidence_observed_at",
        "tactic_evidence",
        ["observed_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_tactic_evidence_observed_at", table_name="tactic_evidence")
    with op.batch_alter_table("tactic_evidence") as batch:
        batch.drop_constraint(
            "fk_tactic_evidence_source_snapshot_id_source_snapshots",
            type_="foreignkey",
        )
        batch.drop_column("source_snapshot_id")
        batch.drop_column("observed_at")

    with op.batch_alter_table("feedback_events") as batch:
        batch.drop_constraint(
            "fk_feedback_events_source_snapshot_id_source_snapshots",
            type_="foreignkey",
        )
        batch.drop_column("source_snapshot_id")
        batch.drop_column("rules_version")
        batch.drop_column("original_value_json")

    op.drop_index(
        "uq_model_releases_production_by_type",
        table_name="model_releases",
    )
    op.drop_index("ix_model_releases_model_type", table_name="model_releases")
    with op.batch_alter_table("model_releases") as batch:
        batch.drop_column("model_type")

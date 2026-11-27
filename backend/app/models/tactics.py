from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin


class TacticTaxonomy(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "tactic_taxonomy"
    __table_args__ = (
        UniqueConstraint("version", "code", name="uq_tactic_taxonomy_version_code"),
        Index("ix_tactic_taxonomy_parent", "version", "parent_code"),
    )

    version: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    parent_code: Mapped[str | None] = mapped_column(String(80))
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class TacticRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "tactic_records"
    __table_args__ = (
        Index("ix_tactic_records_team_map", "team_id", "map_id", "tactic_type"),
        Index("ix_tactic_records_review", "review_status"),
    )

    team_id: Mapped[UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    match_id: Mapped[UUID | None] = mapped_column(ForeignKey("matches.id"), index=True)
    round_id: Mapped[UUID | None] = mapped_column(ForeignKey("rounds.id"), index=True)
    map_id: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    side: Mapped[str] = mapped_column(String(20), nullable=False)
    acting_team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"), nullable=False)
    opponent_team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"), nullable=False)
    ban_context_json: Mapped[list[str] | dict[str, Any]] = mapped_column(JSON, nullable=False)
    lineup: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    player_lineup: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    sample_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    win_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    loss_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    taxonomy_id: Mapped[UUID | None] = mapped_column(ForeignKey("tactic_taxonomy.id"))
    tactic_type: Mapped[str] = mapped_column(String(160), nullable=False)
    target_site: Mapped[str | None] = mapped_column(String(100))
    tempo: Mapped[str | None] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(Text)
    style_epoch: Mapped[str] = mapped_column(String(80), nullable=False)
    taxonomy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    source_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_snapshots.id"))
    review_status: Mapped[str] = mapped_column(String(30), default="staged", nullable=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    reviewer_a_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewer_b_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TacticLabel(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "tactic_labels"
    __table_args__ = (UniqueConstraint("tactic_record_id", "taxonomy_id", name="uq_tactic_label"),)

    tactic_record_id: Mapped[UUID] = mapped_column(
        ForeignKey("tactic_records.id", ondelete="CASCADE"), index=True, nullable=False
    )
    taxonomy_id: Mapped[UUID] = mapped_column(
        ForeignKey("tactic_taxonomy.id", ondelete="RESTRICT"), nullable=False
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reviewer_a_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewer_b_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    consistency: Mapped[float | None] = mapped_column(Float)


class TacticEvidence(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "tactic_evidence"
    __table_args__ = (Index("ix_tactic_evidence_record", "tactic_record_id"),)

    tactic_record_id: Mapped[UUID] = mapped_column(
        ForeignKey("tactic_records.id", ondelete="CASCADE"), index=True, nullable=False
    )
    evidence_type: Mapped[str] = mapped_column(String(40), nullable=False)
    uri: Mapped[str | None] = mapped_column(String(1000))
    timestamp_seconds: Mapped[int | None] = mapped_column()
    evidence_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    transcript: Mapped[str | None] = mapped_column(Text)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    source_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_snapshots.id"))
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    review_status: Mapped[str] = mapped_column(String(30), default="needs_review", nullable=False)


class TacticPrediction(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "tactic_predictions"
    __table_args__ = (Index("ix_tactic_predictions_team_map", "team_id", "map_id"),)

    prediction_id: Mapped[UUID] = mapped_column(
        ForeignKey("predictions.id", ondelete="RESTRICT"), unique=True, nullable=False
    )
    model_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("model_runs.id", ondelete="RESTRICT"), nullable=False
    )
    team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"), nullable=False)
    map_id: Mapped[str] = mapped_column(String(80), nullable=False)
    prediction_stage: Mapped[str] = mapped_column(String(40), nullable=False)
    top3_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    lineup_candidates_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    evidence_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    warnings_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)

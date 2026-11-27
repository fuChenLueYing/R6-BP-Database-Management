from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin


class ModelRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "model_runs"
    __table_args__ = (
        Index("ix_model_runs_type_scope", "model_type", "scope_type", "scope_id"),
        Index("ix_model_runs_status", "status"),
    )

    model_type: Mapped[str] = mapped_column(String(50), nullable=False)
    version: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    algorithm: Mapped[str] = mapped_column(String(120), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(30), default="global", nullable=False)
    scope_id: Mapped[str | None] = mapped_column(String(120))
    team_id: Mapped[UUID | None] = mapped_column(ForeignKey("teams.id"), index=True)
    training_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_snapshots.id"))
    rules_version: Mapped[str | None] = mapped_column(String(80))
    taxonomy_version: Mapped[str | None] = mapped_column(String(80))
    style_epoch: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(30), default="candidate", nullable=False)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    validation_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    model_card_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    code_commit: Mapped[str | None] = mapped_column(String(80))
    dependency_lock_hash: Mapped[str | None] = mapped_column(String(128))
    artifact_uri: Mapped[str | None] = mapped_column(String(500))
    artifact_hash: Mapped[str | None] = mapped_column(String(128))
    random_seed: Mapped[int] = mapped_column(Integer, default=42017, nullable=False)
    trained_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    trained_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Prediction(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "predictions"
    __table_args__ = (
        Index("ix_predictions_match_stage", "match_id", "prediction_stage"),
        Index("ix_predictions_teams", "team_a_id", "team_b_id", "acting_team_id"),
    )

    prediction_type: Mapped[str] = mapped_column(String(50), nullable=False)
    prediction_stage: Mapped[str] = mapped_column(String(40), nullable=False)
    match_id: Mapped[UUID | None] = mapped_column(ForeignKey("matches.id"), index=True)
    model_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("model_runs.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    data_snapshot_id: Mapped[UUID] = mapped_column(
        ForeignKey("source_snapshots.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    rules_version: Mapped[str] = mapped_column(String(80), nullable=False)
    team_a_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"), nullable=False)
    team_b_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"), nullable=False)
    acting_team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"), nullable=False)
    target_team_id: Mapped[UUID | None] = mapped_column(ForeignKey("teams.id"))
    status: Mapped[str] = mapped_column(String(30), default="ok", nullable=False)
    probabilities_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    intervals_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    scenarios_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    warnings_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    input_cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    immutable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)


class Decision(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "decisions"
    __table_args__ = (Index("ix_decisions_prediction", "prediction_id", unique=True),)

    prediction_id: Mapped[UUID] = mapped_column(
        ForeignKey("predictions.id", ondelete="RESTRICT"), unique=True, nullable=False
    )
    analyst_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    selected_action_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    model_action_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    reason_code: Mapped[str] = mapped_column(String(40), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    signature_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    supersedes_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("decisions.id", ondelete="RESTRICT")
    )
    confidence_at_sign: Mapped[float | None] = mapped_column(Float)

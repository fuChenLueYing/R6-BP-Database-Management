from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class FeedbackEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "feedback_events"
    __table_args__ = (
        Index("ix_feedback_prediction", "prediction_id"),
        Index("ix_feedback_status", "review_status"),
    )

    prediction_id: Mapped[UUID] = mapped_column(
        ForeignKey("predictions.id", ondelete="RESTRICT"), nullable=False
    )
    actual_sequence_json: Mapped[dict[str, Any] | list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False
    )
    correction_type: Mapped[str] = mapped_column(String(30), nullable=False)
    original_value_json: Mapped[Any | None] = mapped_column(JSON)
    corrected_value_json: Mapped[Any | None] = mapped_column(JSON)
    reason_code: Mapped[str] = mapped_column(String(40), nullable=False)
    reason_text: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    rules_version: Mapped[str | None] = mapped_column(String(80))
    source_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_snapshots.id"))
    team_a_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"), nullable=False)
    team_b_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"), nullable=False)
    acting_team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id"), nullable=False)
    target_team_id: Mapped[UUID | None] = mapped_column(ForeignKey("teams.id"))
    review_status: Mapped[str] = mapped_column(String(30), default="draft", nullable=False)
    entered_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RewardEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "reward_events"

    feedback_id: Mapped[UUID] = mapped_column(
        ForeignKey("feedback_events.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    reward_value: Mapped[float] = mapped_column(Float, nullable=False)
    reward_components_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    reward_version: Mapped[str] = mapped_column(String(80), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(40), nullable=False)
    random_seed: Mapped[int] = mapped_column(default=42017, nullable=False)
    accepted_for_training: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approved_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))


class PolicySnapshot(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "policy_snapshots"
    __table_args__ = (Index("ix_policy_snapshots_model", "model_run_id"),)

    model_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("model_runs.id", ondelete="RESTRICT"), nullable=False
    )
    algorithm: Mapped[str] = mapped_column(String(80), nullable=False)
    action_space_version: Mapped[str] = mapped_column(String(80), nullable=False)
    state_count: Mapped[int] = mapped_column(default=0, nullable=False)
    transition_count: Mapped[int] = mapped_column(default=0, nullable=False)
    reviewed_tactic_count: Mapped[int] = mapped_column(default=0, nullable=False)
    support_metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    ope_method: Mapped[str] = mapped_column(String(80), nullable=False)
    ope_metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="candidate", nullable=False)


class DriftEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "drift_events"
    __table_args__ = (Index("ix_drift_events_team_status", "team_id", "status"),)

    team_id: Mapped[UUID | None] = mapped_column(ForeignKey("teams.id"), index=True)
    model_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("model_runs.id"))
    metric: Mapped[str] = mapped_column(String(80), nullable=False)
    observed_value: Mapped[float] = mapped_column(Float, nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="observing", nullable=False)
    style_epoch: Mapped[str | None] = mapped_column(String(80))
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    recommended_action: Mapped[str | None] = mapped_column(String(300))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModelRelease(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "model_releases"
    __table_args__ = (
        Index("ix_model_releases_model", "model_run_id"),
        Index("ix_model_releases_model_type", "model_type"),
        Index("ix_model_releases_stage", "stage"),
        Index("ix_model_releases_pointer", "is_production_pointer"),
        Index(
            "uq_model_releases_production_by_type",
            "model_type",
            unique=True,
            sqlite_where=text("is_production_pointer = 1"),
            postgresql_where=text("is_production_pointer"),
        ),
    )

    model_type: Mapped[str] = mapped_column(String(50), nullable=False)
    model_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("model_runs.id", ondelete="RESTRICT"), nullable=False
    )
    previous_model_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("model_runs.id"))
    stage: Mapped[str] = mapped_column(String(30), nullable=False)
    is_production_pointer: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approver_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str | None] = mapped_column(Text)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

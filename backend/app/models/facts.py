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

from app.models.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class MapResult(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "map_results"
    __table_args__ = (
        UniqueConstraint("match_id", "map_order", name="uq_map_result_order"),
        Index("ix_map_results_match_map", "match_id", "map_id"),
    )

    match_id: Mapped[UUID] = mapped_column(
        ForeignKey("matches.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    map_id: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    map_order: Mapped[int] = mapped_column(Integer, nullable=False)
    team_a_rounds: Mapped[int] = mapped_column(Integer, nullable=False)
    team_b_rounds: Mapped[int] = mapped_column(Integer, nullable=False)
    winner_team_id: Mapped[UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), nullable=False
    )
    side_assignments: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    overtime_assignments: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    review_status: Mapped[str] = mapped_column(String(30), default="staged", nullable=False)
    source_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_snapshots.id"))


class VetoState(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "veto_states"
    __table_args__ = (
        UniqueConstraint("match_id", "sequence_index", name="uq_veto_state_sequence"),
    )

    match_id: Mapped[UUID] = mapped_column(
        ForeignKey("matches.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    data_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_snapshots.id"))
    rules_version: Mapped[str] = mapped_column(String(80), nullable=False)
    sequence_index: Mapped[int] = mapped_column(Integer, nullable=False)
    state_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    state_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class VetoAction(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "veto_actions"
    __table_args__ = (
        UniqueConstraint("veto_state_id", "sequence_index", name="uq_veto_action_sequence"),
        UniqueConstraint("veto_state_id", "action_id", name="uq_veto_action_id"),
    )

    veto_state_id: Mapped[UUID] = mapped_column(
        ForeignKey("veto_states.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    actor_team_id: Mapped[UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    action_type: Mapped[str] = mapped_column(String(40), nullable=False)
    target: Mapped[str] = mapped_column(String(80), nullable=False)
    action_id: Mapped[str] = mapped_column(String(180), nullable=False)
    action_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    sequence_index: Mapped[int] = mapped_column(Integer, nullable=False)
    legal: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    model_probability: Mapped[float | None] = mapped_column(Float)
    reason_code: Mapped[str | None] = mapped_column(String(40))


class Round(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "rounds"
    __table_args__ = (
        UniqueConstraint("map_result_id", "round_number", name="uq_round_number"),
        Index("ix_rounds_as_of", "as_of_time"),
    )

    map_result_id: Mapped[UUID] = mapped_column(
        ForeignKey("map_results.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    half: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    attacking_team_id: Mapped[UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), nullable=False
    )
    defending_team_id: Mapped[UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), nullable=False
    )
    winner_team_id: Mapped[UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), nullable=False
    )
    outcome: Mapped[str] = mapped_column(String(60), nullable=False)
    score_a_before: Mapped[int] = mapped_column(Integer, nullable=False)
    score_b_before: Mapped[int] = mapped_column(Integer, nullable=False)
    as_of_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)


class OperatorBan(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "operator_bans"
    __table_args__ = (
        UniqueConstraint("round_id", "sequence_index", name="uq_operator_ban_sequence"),
    )

    round_id: Mapped[UUID] = mapped_column(
        ForeignKey("rounds.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    team_id: Mapped[UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), nullable=False
    )
    action_type: Mapped[str] = mapped_column(String(20), nullable=False)
    operator_id: Mapped[str] = mapped_column(String(80), nullable=False)
    sequence_index: Mapped[int] = mapped_column(Integer, nullable=False)
    rules_source: Mapped[str] = mapped_column(String(200), nullable=False)


class VodAnnotation(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "vod_annotations"
    __table_args__ = (
        UniqueConstraint("round_id", "timestamp_seconds", name="uq_vod_round_timestamp"),
    )

    round_id: Mapped[UUID] = mapped_column(
        ForeignKey("rounds.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    timestamp_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    screenshot_uri: Mapped[str | None] = mapped_column(String(500))
    evidence_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    review_status: Mapped[str] = mapped_column(String(30), default="needs_review", nullable=False)

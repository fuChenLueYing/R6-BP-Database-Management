from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Competition(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "competitions"

    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    stage: Mapped[str | None] = mapped_column(String(120))
    region: Mapped[str | None] = mapped_column(String(80))
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(30), default="active", nullable=False)
    license_status: Mapped[str] = mapped_column(String(30), default="fixture", nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class Team(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "teams"

    name: Mapped[str] = mapped_column(String(160), unique=True, index=True, nullable=False)
    short_name: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    region: Mapped[str] = mapped_column(String(80), nullable=False)
    aliases: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    default_style_epoch: Mapped[str] = mapped_column(
        String(40), default="2026.4-alpha", nullable=False
    )


class CompetitionTeam(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "competition_teams"
    __table_args__ = (
        UniqueConstraint("competition_id", "team_id", name="uq_competition_team"),
        Index("ix_competition_teams_competition_confirmed", "competition_id", "confirmed"),
    )

    competition_id: Mapped[UUID] = mapped_column(
        ForeignKey("competitions.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    team_id: Mapped[UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    confirmed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    source_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_snapshots.id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))


class Roster(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "rosters"
    __table_args__ = (Index("ix_rosters_team_interval", "team_id", "valid_from", "valid_to"),)

    team_id: Mapped[UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    player_handle: Mapped[str] = mapped_column(String(100), nullable=False)
    player_name: Mapped[str | None] = mapped_column(String(160))
    role: Mapped[str | None] = mapped_column(String(60))
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    review_status: Mapped[str] = mapped_column(String(30), default="verified", nullable=False)
    source_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_snapshots.id"))


class Patch(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "patches"

    version: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    released_on: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(String(1000))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class MapPoolVersion(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "map_pool_versions"
    __table_args__ = (
        UniqueConstraint("competition_id", "version", name="uq_map_pool_competition_version"),
    )

    competition_id: Mapped[UUID] = mapped_column(
        ForeignKey("competitions.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    version: Mapped[str] = mapped_column(String(80), nullable=False)
    maps: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    active_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    active_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    patch_version: Mapped[str | None] = mapped_column(String(80))
    source_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_snapshots.id"))


class Match(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "matches"
    __table_args__ = (
        CheckConstraint("team_a_id <> team_b_id", name="match_teams_distinct"),
        Index("ix_matches_competition_scheduled", "competition_id", "scheduled_at"),
        Index("ix_matches_teams_scheduled", "team_a_id", "team_b_id", "scheduled_at"),
    )

    competition_id: Mapped[UUID] = mapped_column(
        ForeignKey("competitions.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    team_a_id: Mapped[UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    team_b_id: Mapped[UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    best_of: Mapped[int] = mapped_column(default=3, nullable=False)
    rules_version: Mapped[str] = mapped_column(String(80), nullable=False)
    map_pool_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("map_pool_versions.id", ondelete="RESTRICT"), nullable=False
    )
    data_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_snapshots.id"))
    stage: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(30), default="scheduled", nullable=False)
    external_ref: Mapped[str | None] = mapped_column(String(120), index=True)

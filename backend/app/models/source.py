from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class SourceSnapshot(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "source_snapshots"
    __table_args__ = (
        Index("ix_source_snapshots_cutoff", "as_of_time"),
        Index("ix_source_snapshots_hash", "content_hash"),
    )

    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(1000))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_revision: Mapped[str | None] = mapped_column(String(120))
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(80), nullable=False)
    as_of_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="staged", nullable=False)
    license_status: Mapped[str] = mapped_column(String(40), default="fixture", nullable=False)
    published_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    immutable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class IngestJob(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "ingest_jobs"

    channel: Mapped[str] = mapped_column(String(40), default="manual_only", nullable=False)
    job_type: Mapped[str] = mapped_column(String(80), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(
        String(180), unique=True, index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True, nullable=False)
    input_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    source_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_snapshots.id"))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    success_count: Mapped[int] = mapped_column(default=0, nullable=False)
    failure_count: Mapped[int] = mapped_column(default=0, nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)


class ManualOverride(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "manual_overrides"
    __table_args__ = (
        Index("ix_manual_overrides_target", "target_table", "target_id"),
        Index("ix_manual_overrides_status", "status"),
        Index(
            "uq_manual_overrides_active_target_field",
            "target_table",
            "target_id",
            "field_name",
            unique=True,
            sqlite_where=text("status IN ('needs_review', 'verified')"),
            postgresql_where=text("status IN ('needs_review', 'verified')"),
        ),
    )

    target_table: Mapped[str] = mapped_column(String(80), nullable=False)
    target_id: Mapped[str] = mapped_column(String(120), nullable=False)
    field_name: Mapped[str] = mapped_column(String(120), nullable=False)
    original_value: Mapped[Any | None] = mapped_column(JSON)
    proposed_value: Mapped[Any] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="needs_review", nullable=False)
    reason_code: Mapped[str] = mapped_column(String(40), nullable=False)
    reason_text: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    source_snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_snapshots.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    row_version: Mapped[int] = mapped_column(default=1, nullable=False)

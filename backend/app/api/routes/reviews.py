from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import CursorResult, select, update
from sqlalchemy.exc import IntegrityError

from app.deps import AnalystUser, CurrentUser, DbSession
from app.models import (
    Competition,
    ManualOverride,
    MapResult,
    Match,
    Round,
    TacticRecord,
    Team,
)
from app.schemas import (
    ManualOverrideCreate,
    ManualOverrideDecision,
    ManualOverrideRead,
    ManualOverrideRevoke,
)
from app.services.audit import append_audit_event

router = APIRouter(prefix="/api/v1/reviews", tags=["字段审核"])

ALLOWED_TARGETS = {
    "competitions": Competition,
    "teams": Team,
    "matches": Match,
    "map_results": MapResult,
    "rounds": Round,
    "tactic_records": TacticRecord,
}
ALLOWED_FIELDS = {
    "competitions": {"name", "stage", "region", "status", "license_status"},
    "teams": {"name", "short_name", "region", "aliases", "is_active", "default_style_epoch"},
    "matches": {"stage", "status"},
    "map_results": {
        "team_a_rounds",
        "team_b_rounds",
        "winner_team_id",
        "review_status",
    },
    "rounds": {"outcome", "winner_team_id", "notes"},
    "tactic_records": {"tactic_type", "target_site", "tempo", "description", "review_status"},
}


@router.get("", response_model=list[ManualOverrideRead])
def list_reviews(
    _: CurrentUser,
    db: DbSession,
    status_filter: str | None = Query(default=None, alias="status"),
) -> list[ManualOverride]:
    statement = select(ManualOverride).order_by(ManualOverride.created_at.desc())
    if status_filter:
        statement = statement.where(ManualOverride.status == status_filter)
    return list(db.scalars(statement).all())


@router.get("/{review_id}", response_model=ManualOverrideRead)
def get_review(review_id: UUID, _: CurrentUser, db: DbSession) -> ManualOverride:
    review = db.get(ManualOverride, review_id)
    if review is None:
        raise HTTPException(status_code=404, detail={"code": "review_not_found"})
    return review


@router.post("", response_model=ManualOverrideRead, status_code=status.HTTP_201_CREATED)
def create_review(
    request: ManualOverrideCreate,
    db: DbSession,
    actor: AnalystUser,
) -> ManualOverride:
    model = ALLOWED_TARGETS.get(request.target_table)
    if model is None:
        raise HTTPException(status_code=422, detail={"code": "target_table_not_reviewable"})
    if request.field_name not in ALLOWED_FIELDS[request.target_table]:
        raise HTTPException(status_code=422, detail={"code": "field_not_reviewable"})
    try:
        target_id = UUID(request.target_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "target_id_must_be_uuid"}) from exc
    if db.get(model, target_id) is None:
        raise HTTPException(status_code=404, detail={"code": "target_not_found"})
    target = db.get(model, target_id)
    try:
        column = model.__table__.columns[request.field_name]
        proposed_value = _coerce_value(column.type, request.proposed_value)
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "proposed_value_incompatible_with_target_field"},
        ) from exc
    existing = db.scalar(
        select(ManualOverride).where(
            ManualOverride.target_table == request.target_table,
            ManualOverride.target_id == request.target_id,
            ManualOverride.field_name == request.field_name,
            ManualOverride.status.in_(["needs_review", "verified"]),
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "field_already_has_pending_or_confirmed_override",
                "existing_review_id": str(existing.id),
                "existing_status": existing.status,
            },
        )
    review = ManualOverride(
        target_table=request.target_table,
        target_id=request.target_id,
        field_name=request.field_name,
        original_value=getattr(target, request.field_name),
        proposed_value=proposed_value,
        status="needs_review",
        reason_code=request.reason_code,
        reason_text=request.reason_text,
        confidence=request.confidence,
        requested_by=actor.id,
        source_snapshot_id=request.source_snapshot_id,
        row_version=1,
    )
    db.add(review)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        existing = db.scalar(
            select(ManualOverride).where(
                ManualOverride.target_table == request.target_table,
                ManualOverride.target_id == request.target_id,
                ManualOverride.field_name == request.field_name,
                ManualOverride.status.in_(["needs_review", "verified"]),
            )
        )
        raise HTTPException(
            status_code=409,
            detail={
                "code": "field_already_has_pending_or_confirmed_override",
                "existing_review_id": str(existing.id) if existing else None,
                "existing_status": existing.status if existing else None,
            },
        ) from exc
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="manual_override_create",
        object_type="manual_override",
        object_id=review.id,
        result="success",
        reason=request.reason_code,
        after_value={
            "target_table": request.target_table,
            "target_id": request.target_id,
            "field_name": request.field_name,
            "proposed_value": request.proposed_value,
        },
    )
    db.commit()
    return review


@router.post("/{review_id}/revoke", response_model=ManualOverrideRead)
def revoke_review(
    review_id: UUID,
    request: ManualOverrideRevoke,
    db: DbSession,
    actor: AnalystUser,
) -> ManualOverride:
    review = db.get(ManualOverride, review_id)
    if review is None:
        raise HTTPException(status_code=404, detail={"code": "review_not_found"})
    if review.status != "verified":
        raise HTTPException(status_code=409, detail={"code": "review_is_not_verified"})
    if review.row_version != request.expected_version:
        raise HTTPException(
            status_code=409,
            detail={"code": "review_version_conflict"},
        )
    model = ALLOWED_TARGETS[review.target_table]
    target = db.get(model, UUID(review.target_id))
    if target is None:
        raise HTTPException(status_code=409, detail={"code": "review_target_missing"})
    try:
        column = model.__table__.columns[review.field_name]
        restored_value = _coerce_value(column.type, review.original_value)
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "original_value_incompatible_with_target_field"},
        ) from exc
    before = getattr(target, review.field_name)
    reviewed_at = datetime.now(UTC)
    claimed = cast(
        CursorResult[Any],
        db.execute(
            update(ManualOverride)
            .where(
                ManualOverride.id == review.id,
                ManualOverride.status == "verified",
                ManualOverride.row_version == request.expected_version,
            )
            .values(
                status="superseded",
                reviewed_by=actor.id,
                reviewed_at=reviewed_at,
                row_version=request.expected_version + 1,
            )
        ),
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={"code": "review_version_conflict"},
        )
    setattr(target, review.field_name, restored_value)
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="manual_override_revoke",
        object_type="manual_override",
        object_id=review.id,
        result="success",
        reason=request.reason,
        before_value={
            "status": "verified",
            "row_version": request.expected_version,
            "target_value": before,
        },
        after_value={
            "status": "superseded",
            "row_version": request.expected_version + 1,
            "target_value": restored_value,
        },
    )
    db.commit()
    db.refresh(review)
    return review


@router.post("/{review_id}/decision", response_model=ManualOverrideRead)
def decide_review(
    review_id: UUID,
    request: ManualOverrideDecision,
    db: DbSession,
    actor: AnalystUser,
) -> ManualOverride:
    review = db.get(ManualOverride, review_id)
    if review is None:
        raise HTTPException(status_code=404, detail={"code": "review_not_found"})
    if review.status != "needs_review":
        raise HTTPException(status_code=409, detail={"code": "review_not_pending"})
    if review.row_version != request.expected_version:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "review_version_conflict",
                "expected_version": review.row_version,
            },
        )
    updated_target = None
    proposed_target_value = None
    before_target_value = None
    if request.decision == "verified":
        model = ALLOWED_TARGETS[review.target_table]
        target = db.get(model, UUID(review.target_id))
        if target is None:
            raise HTTPException(status_code=409, detail={"code": "review_target_missing"})
        try:
            column = model.__table__.columns[review.field_name]
            value = _coerce_value(column.type, review.proposed_value)
        except (KeyError, ValueError, TypeError) as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "proposed_value_incompatible_with_target_field"},
            ) from exc
        before_target_value = getattr(target, review.field_name)
        updated_target = target
        proposed_target_value = value
    reviewed_at = datetime.now(UTC)
    claimed = cast(
        CursorResult[Any],
        db.execute(
            update(ManualOverride)
            .where(
                ManualOverride.id == review.id,
                ManualOverride.status == "needs_review",
                ManualOverride.row_version == request.expected_version,
            )
            .values(
                status=request.decision,
                reviewed_by=actor.id,
                reviewed_at=reviewed_at,
                row_version=request.expected_version + 1,
            )
        ),
    )
    if claimed.rowcount != 1:
        db.rollback()
        current = db.get(ManualOverride, review.id)
        if current is None:
            raise HTTPException(status_code=404, detail={"code": "review_not_found"})
        if current.status != "needs_review":
            raise HTTPException(status_code=409, detail={"code": "review_not_pending"})
        raise HTTPException(
            status_code=409,
            detail={
                "code": "review_version_conflict",
                "expected_version": current.row_version,
            },
        )
    if updated_target is not None and proposed_target_value is not None:
        setattr(updated_target, review.field_name, proposed_target_value)
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="manual_override_decision",
        object_type="manual_override",
        object_id=review.id,
        result=request.decision,
        reason=request.reason,
        before_value={"status": "needs_review", "row_version": request.expected_version},
        after_value={
            "status": request.decision,
            "row_version": request.expected_version + 1,
            "target_table": review.target_table,
            "target_id": review.target_id,
            "field_name": review.field_name,
            "target_before": before_target_value,
            "target_after": getattr(updated_target, review.field_name) if updated_target else None,
        },
    )
    db.commit()
    db.refresh(review)
    return review


def _coerce_value(column_type, value):
    type_name = column_type.__class__.__name__
    if type_name == "Uuid" and isinstance(value, str):
        return UUID(value)
    if type_name == "Boolean" and isinstance(value, str):
        normalized = value.casefold()
        if normalized in {"true", "1", "yes"}:
            return True
        if normalized in {"false", "0", "no"}:
            return False
    if type_name == "Integer":
        return int(value)
    return value

from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.deps import AnalystUser, CurrentUser, DbSession
from app.models import FeedbackEvent, Prediction
from app.schemas import FeedbackCreate, FeedbackRead, FeedbackReviewRequest
from app.services.feedback import create_feedback, review_feedback

router = APIRouter(prefix="/api/v1/feedback", tags=["赛后反馈"])


@router.get("", response_model=list[FeedbackRead])
def list_feedback(_: CurrentUser, db: DbSession) -> list[FeedbackEvent]:
    return list(db.scalars(select(FeedbackEvent).order_by(FeedbackEvent.created_at.desc())).all())


@router.get("/export/candidates", response_model=dict)
def export_candidate_feedback(
    _: AnalystUser,
    db: DbSession,
) -> dict:
    rows = db.scalars(
        select(FeedbackEvent)
        .where(FeedbackEvent.review_status == "accepted")
        .order_by(FeedbackEvent.created_at)
    ).all()
    return {
        "evidence_type": "test",
        "training_allowed": False,
        "reason": "formal_real_data_and_release_gates_not_met",
        "accepted_count": len(rows),
        "rows": [
            {
                "feedback_id": str(row.id),
                "prediction_id": str(row.prediction_id),
                "actual_sequence": row.actual_sequence_json,
                "correction_type": row.correction_type,
                "original_value": row.original_value_json,
                "corrected_value": row.corrected_value_json,
                "reason_code": row.reason_code,
                "reason_text": row.reason_text,
                "evidence": row.evidence_json,
                "rules_version": row.rules_version,
                "source_snapshot_id": str(row.source_snapshot_id)
                if row.source_snapshot_id
                else None,
                "reviewed_by": str(row.reviewed_by) if row.reviewed_by else None,
                "reviewed_at": row.reviewed_at,
            }
            for row in rows
        ],
    }


@router.get("/diff/{prediction_id}", response_model=dict)
def feedback_diff(
    prediction_id: UUID,
    _: CurrentUser,
    db: DbSession,
) -> dict:
    prediction = db.get(Prediction, prediction_id)
    if prediction is None:
        raise HTTPException(status_code=404, detail={"code": "prediction_not_found"})
    rows = db.scalars(
        select(FeedbackEvent)
        .where(FeedbackEvent.prediction_id == prediction_id)
        .order_by(FeedbackEvent.created_at)
    ).all()
    return {
        "prediction_id": str(prediction.id),
        "prediction": {
            "prediction_type": prediction.prediction_type,
            "prediction_stage": prediction.prediction_stage,
            "status": prediction.status,
            "probabilities": prediction.probabilities_json,
            "intervals": prediction.intervals_json,
            "evidence": prediction.evidence_json,
            "warnings": prediction.warnings_json,
            "immutable": prediction.immutable,
            "rules_version": prediction.rules_version,
            "data_snapshot_id": str(prediction.data_snapshot_id),
            "generated_at": prediction.created_at,
        },
        "feedback": [
            {
                "id": str(row.id),
                "actual_sequence": row.actual_sequence_json,
                "correction_type": row.correction_type,
                "original_value": row.original_value_json,
                "corrected_value": row.corrected_value_json,
                "reason_code": row.reason_code,
                "reason_text": row.reason_text,
                "evidence": row.evidence_json,
                "review_status": row.review_status,
                "entered_by": str(row.entered_by),
                "reviewed_by": str(row.reviewed_by) if row.reviewed_by else None,
                "reviewed_at": row.reviewed_at,
            }
            for row in rows
        ],
        "differences": [
            {
                "feedback_id": str(row.id),
                "changed_fields": _changed_fields(
                    row.original_value_json,
                    row.corrected_value_json,
                ),
                "actual_sequence": row.actual_sequence_json,
            }
            for row in rows
        ],
        "review_status": (
            "accepted"
            if rows and all(row.review_status == "accepted" for row in rows)
            else "pending_or_mixed"
        ),
    }


@router.post(
    "",
    response_model=FeedbackRead,
    status_code=status.HTTP_201_CREATED,
)
def submit_feedback(
    request: FeedbackCreate,
    db: DbSession,
    actor: AnalystUser,
) -> FeedbackEvent:
    try:
        return create_feedback(db, request, actor)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail={"code": str(exc)}) from exc


@router.post("/{feedback_id}/review", response_model=FeedbackRead)
def review(
    feedback_id: UUID,
    request: FeedbackReviewRequest,
    db: DbSession,
    actor: AnalystUser,
) -> FeedbackEvent:
    try:
        return review_feedback(db, feedback_id=feedback_id, request=request, actor=actor)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail={"code": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc


def _changed_fields(original: object, corrected: object) -> list[str]:
    if isinstance(original, dict) and isinstance(corrected, dict):
        return sorted(
            key for key in set(original) | set(corrected) if original.get(key) != corrected.get(key)
        )
    return [] if original == corrected else ["$"]

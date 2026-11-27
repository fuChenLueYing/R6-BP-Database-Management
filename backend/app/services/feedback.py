from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import FeedbackEvent, Prediction, User
from app.schemas import FeedbackCreate, FeedbackReviewRequest
from app.services.audit import append_audit_event


def create_feedback(
    db: Session,
    request: FeedbackCreate,
    actor: User,
) -> FeedbackEvent:
    prediction = db.get(Prediction, request.prediction_id)
    if prediction is None:
        raise LookupError("prediction_not_found")
    if not prediction.immutable:
        raise ValueError("prediction_must_be_immutable")
    event = FeedbackEvent(
        prediction_id=prediction.id,
        actual_sequence_json=request.actual_sequence,
        correction_type=request.correction_type,
        original_value_json=request.original_value,
        corrected_value_json=request.corrected_value,
        reason_code=request.reason_code,
        reason_text=request.reason_text,
        evidence_json=request.evidence,
        rules_version=prediction.rules_version,
        source_snapshot_id=prediction.data_snapshot_id,
        team_a_id=prediction.team_a_id,
        team_b_id=prediction.team_b_id,
        acting_team_id=prediction.acting_team_id,
        target_team_id=prediction.target_team_id,
        review_status="submitted",
        entered_by=actor.id,
    )
    db.add(event)
    db.flush()
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="feedback_submit",
        object_type="feedback_event",
        object_id=event.id,
        result="success",
        reason=request.reason_code,
        after_value={"prediction_id": str(prediction.id)},
    )
    db.commit()
    return event


def review_feedback(
    db: Session,
    *,
    feedback_id: UUID,
    request: FeedbackReviewRequest,
    actor: User,
) -> FeedbackEvent:
    if actor.role not in {"analyst", "admin"}:
        raise ValueError("analyst_role_required")
    event = db.get(FeedbackEvent, feedback_id)
    if event is None:
        raise LookupError("feedback_not_found")
    if event.review_status != "submitted":
        raise ValueError("feedback_is_not_pending_review")
    event.review_status = request.decision
    event.reviewed_by = actor.id
    event.reviewed_at = datetime.now(UTC)
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="feedback_review",
        object_type="feedback_event",
        object_id=event.id,
        result="success",
        reason=request.note,
        before_value={"status": "submitted"},
        after_value={"status": request.decision},
    )
    db.commit()
    return event

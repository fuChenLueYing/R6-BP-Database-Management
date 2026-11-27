from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Decision, Prediction, User
from app.schemas import DecisionCreate
from app.services.audit import append_audit_event
from app.utils import stable_hash


def sign_prediction_decision(
    db: Session,
    *,
    prediction_id: UUID,
    request: DecisionCreate,
    actor: User,
) -> Decision:
    if actor.role not in {"analyst", "admin"}:
        raise ValueError("analyst_role_required")
    prediction = db.get(Prediction, prediction_id)
    if prediction is None:
        raise LookupError("prediction_not_found")
    if not prediction.immutable:
        raise ValueError("prediction_must_be_immutable")
    existing = db.scalar(select(Decision).where(Decision.prediction_id == prediction.id))
    if existing is not None:
        raise ValueError("prediction_already_signed")
    signed_at = datetime.now(UTC)
    signature_hash = stable_hash(
        {
            "prediction_payload_hash": prediction.payload_hash,
            "selected_action": request.selected_action,
            "model_action": request.model_action,
            "reason_code": request.reason_code,
            "note": request.note,
            "analyst_id": actor.id,
            "signed_at": signed_at,
        }
    )
    decision = Decision(
        id=uuid4(),
        prediction_id=prediction.id,
        analyst_id=actor.id,
        selected_action_json=request.selected_action,
        model_action_json=request.model_action,
        reason_code=request.reason_code,
        note=request.note,
        signed_at=signed_at,
        signature_hash=signature_hash,
        confidence_at_sign=request.confidence_at_sign,
    )
    db.add(decision)
    db.flush()
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="prediction_decision_signed",
        object_type="prediction",
        object_id=prediction.id,
        result="success",
        reason=request.reason_code,
        after_value={
            "decision_id": str(decision.id),
            "selected_action": request.selected_action,
        },
        object_hash=signature_hash,
    )
    db.commit()
    return decision

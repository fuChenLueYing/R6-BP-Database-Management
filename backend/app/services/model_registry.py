from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ModelRelease, ModelRun, User
from app.services.audit import append_audit_event

RELEASE_ORDER = ["candidate", "evaluated", "shadow", "approved", "production"]


class ModelGovernanceError(ValueError):
    pass


def _current_release(db: Session, model_run_id: UUID) -> ModelRelease | None:
    return db.scalar(
        select(ModelRelease)
        .where(ModelRelease.model_run_id == model_run_id)
        .order_by(ModelRelease.created_at.desc())
        .limit(1)
    )


def advance_release(
    db: Session,
    *,
    model_run_id: UUID,
    target_stage: str,
    reason: str,
    evidence: dict[str, Any],
    actor: User,
) -> ModelRelease:
    if actor.role not in {"analyst", "admin"}:
        raise ModelGovernanceError("analyst_role_required")
    if target_stage not in RELEASE_ORDER:
        raise ModelGovernanceError("unknown_release_stage")
    model_run = db.get(ModelRun, model_run_id)
    if model_run is None:
        raise LookupError("model_run_not_found")
    latest = _current_release(db, model_run.id)
    current_stage = latest.stage if latest else "candidate"
    current_index = RELEASE_ORDER.index(current_stage)
    target_index = RELEASE_ORDER.index(target_stage)
    if target_index != current_index + 1:
        raise ModelGovernanceError(
            f"release_must_advance_one_stage:{current_stage}->{target_stage}"
        )

    formal_gate_met = model_run.metrics_json.get("formal_release_gate_met") is True
    if target_stage in {"shadow", "approved", "production"} and not formal_gate_met:
        raise ModelGovernanceError("formal_release_gate_not_met")
    if target_stage == "shadow":
        shadow_states = int((evidence or {}).get("shadow_states", 0))
        if shadow_states < 20:
            raise ModelGovernanceError("shadow_requires_20_comparable_states")
    if target_stage in {"approved", "production"}:
        required_card_fields = {
            "model_id",
            "code_commit",
            "dependency_lock_hash",
            "scope_type",
            "data",
            "metrics",
            "limitations",
            "owners",
        }
        missing_card_fields = sorted(
            field for field in required_card_fields if field not in model_run.model_card_json
        )
        if missing_card_fields:
            raise ModelGovernanceError("model_card_missing_fields:" + ",".join(missing_card_fields))
        if not model_run.model_card_json.get("code_commit"):
            raise ModelGovernanceError("model_card_code_commit_required")
        if not model_run.model_card_json.get("dependency_lock_hash"):
            raise ModelGovernanceError("model_card_dependency_lock_hash_required")
        if not (evidence or {}).get("evaluation_report_hash"):
            raise ModelGovernanceError("evaluation_report_hash_required")
    if target_stage == "production":
        # The current model must first pass explicit human approval.
        if current_stage != "approved":
            raise ModelGovernanceError("production_requires_approved_stage")
        previous_models = db.scalars(
            select(ModelRun).where(
                ModelRun.model_type == model_run.model_type,
                ModelRun.status == "production",
            )
        ).all()
        for previous in previous_models:
            previous.status = "rolled_back"
            previous_release = _current_release(db, previous.id)
            if previous_release:
                previous_release.is_production_pointer = False
        model_run.status = "production"
    else:
        model_run.status = target_stage

    if latest:
        latest.is_production_pointer = False
    release = ModelRelease(
        id=uuid4(),
        model_type=model_run.model_type,
        model_run_id=model_run.id,
        previous_model_run_id=latest.model_run_id if latest else None,
        stage=target_stage,
        is_production_pointer=target_stage == "production",
        approver_id=actor.id,
        reason=reason,
        evidence_json=evidence,
        released_at=datetime.now(UTC),
    )
    db.add(release)
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action=f"model_release:{target_stage}",
        object_type="model_run",
        object_id=model_run.id,
        result="success",
        reason=reason,
        before_value={"stage": current_stage},
        after_value={"stage": target_stage, "release_id": str(release.id)},
        object_hash=model_run.artifact_hash,
    )
    db.commit()
    return release


def rollback_model(
    db: Session,
    *,
    model_type: str,
    target_model_run_id: UUID,
    reason: str,
    actor: User,
) -> ModelRelease:
    if actor.role not in {"analyst", "admin"}:
        raise ModelGovernanceError("analyst_role_required")
    target = db.get(ModelRun, target_model_run_id)
    if target is None or target.model_type != model_type:
        raise LookupError("rollback_target_not_found_for_model_type")
    if not target.artifact_uri:
        # The map baseline is code-defined and has no binary artifact, but still has evidence.
        if target.model_type != "map_probability":
            raise ModelGovernanceError("rollback_target_artifact_missing")
    current = db.scalars(
        select(ModelRun).where(
            ModelRun.model_type == model_type,
            ModelRun.status == "production",
        )
    ).all()
    if not current:
        raise ModelGovernanceError("no_active_production_model")
    was_production = db.scalar(
        select(ModelRelease.id)
        .where(
            ModelRelease.model_run_id == target.id,
            ModelRelease.model_type == model_type,
            ModelRelease.stage == "production",
        )
        .limit(1)
    )
    if was_production is None:
        raise ModelGovernanceError("rollback_target_has_no_production_history")
    for model in current:
        model.status = "rolled_back"
        release = _current_release(db, model.id)
        if release:
            release.is_production_pointer = False
    target.status = "production"
    release = ModelRelease(
        id=uuid4(),
        model_type=model_type,
        model_run_id=target.id,
        previous_model_run_id=current[0].id if current else None,
        stage="production",
        is_production_pointer=True,
        approver_id=actor.id,
        reason=reason,
        evidence_json={"action": "rollback"},
        released_at=datetime.now(UTC),
    )
    db.add(release)
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="model_rollback",
        object_type="model_run",
        object_id=target.id,
        result="success",
        reason=reason,
        after_value={"production_model_run_id": str(target.id)},
        object_hash=target.artifact_hash,
    )
    db.commit()
    return release


def reject_model(
    db: Session,
    *,
    model_run_id: UUID,
    reason: str,
    actor: User,
) -> ModelRelease:
    if actor.role not in {"analyst", "admin"}:
        raise ModelGovernanceError("analyst_role_required")
    model_run = db.get(ModelRun, model_run_id)
    if model_run is None:
        raise LookupError("model_run_not_found")
    if model_run.status == "production":
        raise ModelGovernanceError("production_model_requires_rollback_not_rejection")
    latest = _current_release(db, model_run.id)
    current_stage = latest.stage if latest else "candidate"
    if latest:
        latest.is_production_pointer = False
    model_run.status = "rejected"
    release = ModelRelease(
        id=uuid4(),
        model_type=model_run.model_type,
        model_run_id=model_run.id,
        previous_model_run_id=latest.model_run_id if latest else None,
        stage="rejected",
        is_production_pointer=False,
        approver_id=actor.id,
        reason=reason,
        evidence_json={"action": "reject"},
        released_at=datetime.now(UTC),
    )
    db.add(release)
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="model_reject",
        object_type="model_run",
        object_id=model_run.id,
        result="success",
        reason=reason,
        before_value={"stage": current_stage},
        after_value={"stage": "rejected"},
        object_hash=model_run.artifact_hash,
    )
    db.commit()
    return release

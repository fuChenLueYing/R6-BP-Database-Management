from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.deps import AnalystUser, CurrentUser, DbSession
from app.ml.training import train_baselines
from app.models import DriftEvent, ModelRelease, ModelRun, PolicySnapshot
from app.schemas import (
    ModelRejectRequest,
    ModelReleaseRequest,
    ModelRunRead,
    RollbackRequest,
    TrainingResult,
    TrainModelsRequest,
)
from app.services.model_registry import (
    ModelGovernanceError,
    advance_release,
    reject_model,
    rollback_model,
)

router = APIRouter(prefix="/api/v1/models", tags=["模型治理"])


@router.get("", response_model=list[ModelRunRead])
def list_models(
    _: CurrentUser,
    db: DbSession,
    model_type: str | None = None,
) -> list[ModelRun]:
    statement = select(ModelRun).order_by(ModelRun.created_at.desc())
    if model_type:
        statement = statement.where(ModelRun.model_type == model_type)
    return list(db.scalars(statement).all())


@router.get("/releases", response_model=list[dict])
def list_releases(_: CurrentUser, db: DbSession) -> list[dict]:
    releases = db.scalars(select(ModelRelease).order_by(ModelRelease.created_at.desc())).all()
    return [
        {
            "id": str(release.id),
            "model_type": release.model_type,
            "model_run_id": str(release.model_run_id),
            "stage": release.stage,
            "is_production_pointer": release.is_production_pointer,
            "approver_id": str(release.approver_id) if release.approver_id else None,
            "reason": release.reason,
            "released_at": release.released_at,
        }
        for release in releases
    ]


@router.get("/drift", response_model=list[dict])
def list_drift_events(_: CurrentUser, db: DbSession) -> list[dict]:
    events = db.scalars(select(DriftEvent).order_by(DriftEvent.created_at.desc())).all()
    return [
        {
            "id": str(event.id),
            "team_id": str(event.team_id) if event.team_id else None,
            "metric": event.metric,
            "observed_value": event.observed_value,
            "threshold": event.threshold,
            "status": event.status,
            "style_epoch": event.style_epoch,
            "recommended_action": event.recommended_action,
        }
        for event in events
    ]


@router.get("/policies", response_model=list[dict])
def list_policy_snapshots(_: CurrentUser, db: DbSession) -> list[dict]:
    policies = db.scalars(select(PolicySnapshot).order_by(PolicySnapshot.created_at.desc())).all()
    return [
        {
            "id": str(policy.id),
            "model_run_id": str(policy.model_run_id),
            "algorithm": policy.algorithm,
            "transition_count": policy.transition_count,
            "reviewed_tactic_count": policy.reviewed_tactic_count,
            "support_metrics": policy.support_metrics_json,
            "status": policy.status,
        }
        for policy in policies
    ]


@router.post("/train-baselines", response_model=TrainingResult)
def train_models(
    request: TrainModelsRequest,
    db: DbSession,
    actor: AnalystUser,
) -> TrainingResult:
    try:
        models, warnings = train_baselines(
            db,
            snapshot_id=request.snapshot_id,
            rules_version=request.rules_version,
            actor=actor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail={"code": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc
    return TrainingResult(
        snapshot_id=request.snapshot_id,
        status="completed_with_warnings" if warnings else "completed",
        model_runs=[ModelRunRead.model_validate(model) for model in models],
        warnings=warnings,
    )


@router.post("/{model_run_id}/release", response_model=dict)
def release_model(
    model_run_id: UUID,
    request: ModelReleaseRequest,
    db: DbSession,
    actor: AnalystUser,
) -> dict:
    try:
        release = advance_release(
            db,
            model_run_id=model_run_id,
            target_stage=request.advance_to,
            reason=request.reason,
            evidence=request.evidence,
            actor=actor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail={"code": str(exc)}) from exc
    except ModelGovernanceError as exc:
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc
    return {
        "id": str(release.id),
        "model_type": release.model_type,
        "model_run_id": str(release.model_run_id),
        "stage": release.stage,
        "is_production_pointer": release.is_production_pointer,
    }


@router.post("/{model_run_id}/reject", response_model=dict)
def reject(
    model_run_id: UUID,
    request: ModelRejectRequest,
    db: DbSession,
    actor: AnalystUser,
) -> dict:
    try:
        release = reject_model(
            db,
            model_run_id=model_run_id,
            reason=request.reason,
            actor=actor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail={"code": str(exc)}) from exc
    except ModelGovernanceError as exc:
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc
    return {
        "id": str(release.id),
        "model_type": release.model_type,
        "model_run_id": str(release.model_run_id),
        "stage": release.stage,
        "is_production_pointer": release.is_production_pointer,
    }


@router.post("/{model_type}/rollback", response_model=dict)
def rollback(
    model_type: str,
    request: RollbackRequest,
    db: DbSession,
    actor: AnalystUser,
) -> dict:
    try:
        release = rollback_model(
            db,
            model_type=model_type,
            target_model_run_id=request.target_model_run_id,
            reason=request.reason,
            actor=actor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail={"code": str(exc)}) from exc
    except ModelGovernanceError as exc:
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc
    return {
        "id": str(release.id),
        "model_type": release.model_type,
        "model_run_id": str(release.model_run_id),
        "stage": release.stage,
        "is_production_pointer": release.is_production_pointer,
    }

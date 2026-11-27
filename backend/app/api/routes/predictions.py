from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.deps import AnalystUser, CurrentUser, DbSession
from app.models import Decision, Prediction
from app.schemas import (
    DecisionCreate,
    DecisionRead,
    PredictionEnvelope,
    PredictionRequest,
    SeriesDecisionRequest,
    SeriesSimulationRequest,
    SeriesSimulationResult,
    TacticPredictionRequest,
    VetoPredictionRequest,
)
from app.services.decisions import sign_prediction_decision
from app.services.predictions import (
    PredictionRefused,
    predict_map,
    predict_series_decision,
    predict_tactic,
    predict_veto,
    simulate_series,
)

router = APIRouter(prefix="/api/v1/predictions", tags=["预测与 BP"])


def _envelope(prediction: Prediction) -> PredictionEnvelope:
    return PredictionEnvelope(
        prediction_id=prediction.id,
        prediction_type=prediction.prediction_type,
        prediction_stage=prediction.prediction_stage,
        team_a_id=prediction.team_a_id,
        team_b_id=prediction.team_b_id,
        acting_team_id=prediction.acting_team_id,
        data_snapshot_id=prediction.data_snapshot_id,
        rules_version=prediction.rules_version,
        model_id=prediction.model_run_id,
        generated_at=prediction.created_at,
        status=prediction.status,
        probabilities=prediction.probabilities_json,
        intervals=prediction.intervals_json,
        evidence=prediction.evidence_json,
        scenarios=prediction.scenarios_json,
        warnings=prediction.warnings_json,
    )


@router.get("", response_model=list[PredictionEnvelope])
def list_predictions(
    _: CurrentUser,
    db: DbSession,
    prediction_type: str | None = Query(default=None),
) -> list[PredictionEnvelope]:
    statement = select(Prediction).order_by(Prediction.created_at.desc())
    if prediction_type:
        statement = statement.where(Prediction.prediction_type == prediction_type)
    return [_envelope(prediction) for prediction in db.scalars(statement).all()]


@router.get("/{prediction_id}", response_model=PredictionEnvelope)
def get_prediction(prediction_id: UUID, _: CurrentUser, db: DbSession) -> PredictionEnvelope:
    prediction = db.get(Prediction, prediction_id)
    if prediction is None:
        raise HTTPException(status_code=404, detail={"code": "prediction_not_found"})
    return _envelope(prediction)


@router.post(
    "/map",
    response_model=PredictionEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def create_map_prediction(
    request: PredictionRequest,
    db: DbSession,
    actor: AnalystUser,
) -> PredictionEnvelope:
    try:
        return _envelope(predict_map(db, request, actor))
    except PredictionRefused as exc:
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc


@router.post(
    "/veto",
    response_model=PredictionEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def create_veto_prediction(
    request: VetoPredictionRequest,
    db: DbSession,
    actor: AnalystUser,
) -> PredictionEnvelope:
    try:
        return _envelope(predict_veto(db, request, actor))
    except PredictionRefused as exc:
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc


@router.post(
    "/tactics",
    response_model=PredictionEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def create_tactic_prediction(
    request: TacticPredictionRequest,
    db: DbSession,
    actor: AnalystUser,
) -> PredictionEnvelope:
    try:
        prediction, _ = predict_tactic(db, request, actor)
        return _envelope(prediction)
    except PredictionRefused as exc:
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc


@router.post("/simulate", response_model=SeriesSimulationResult)
def simulate(request: SeriesSimulationRequest, _: AnalystUser) -> SeriesSimulationResult:
    return simulate_series(request)


@router.post(
    "/series-decision",
    response_model=PredictionEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def create_series_decision(
    request: SeriesDecisionRequest,
    db: DbSession,
    actor: AnalystUser,
) -> PredictionEnvelope:
    try:
        return _envelope(predict_series_decision(db, request, actor))
    except PredictionRefused as exc:
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc


@router.post(
    "/{prediction_id}/decision",
    response_model=DecisionRead,
    status_code=status.HTTP_201_CREATED,
)
def sign_decision(
    prediction_id: UUID,
    request: DecisionCreate,
    db: DbSession,
    actor: AnalystUser,
) -> Decision:
    try:
        return sign_prediction_decision(
            db,
            prediction_id=prediction_id,
            request=request,
            actor=actor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail={"code": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc

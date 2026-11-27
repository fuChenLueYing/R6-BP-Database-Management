from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import joblib
import numpy as np
from scipy.stats import beta as beta_distribution
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.domain.bp_rules import BPState, legal_actions
from app.ml.map_model import predict_map_probability, rating_from_rounds
from app.ml.tactic_model import (
    TacticRetrieverArtifact,
    predict_tactics,
    team_lineup_candidates,
)
from app.ml.veto_model import VetoModelArtifact, predict_legal_actions
from app.models import (
    MapPoolVersion,
    MapResult,
    Match,
    ModelRun,
    Prediction,
    Round,
    SourceSnapshot,
    TacticPrediction,
    User,
    VetoAction,
    VetoState,
)
from app.schemas import (
    PredictionRequest,
    SeriesDecisionRequest,
    SeriesSimulationRequest,
    SeriesSimulationResult,
    TacticPredictionRequest,
    VetoPredictionRequest,
)
from app.utils import stable_hash


class PredictionRefused(ValueError):
    """Prediction cannot be generated without exposing a partial success."""


def _production_model(db: Session, model_type: str) -> tuple[ModelRun, list[str]]:
    model = db.scalar(
        select(ModelRun)
        .where(ModelRun.model_type == model_type, ModelRun.status == "production")
        .order_by(ModelRun.evaluated_at.desc(), ModelRun.created_at.desc())
        .limit(1)
    )
    if model is not None:
        return model, []
    fallback = db.scalar(
        select(ModelRun)
        .where(ModelRun.model_type == model_type)
        .order_by(ModelRun.created_at.desc())
        .limit(1)
    )
    if fallback is None:
        raise PredictionRefused(f"no_model_available:{model_type}")
    return fallback, [f"non_production_model_used:{fallback.version}"]


def _validate_context(
    db: Session,
    *,
    match_id: UUID,
    snapshot_id: UUID,
    rules_version: str,
) -> tuple[Match, SourceSnapshot]:
    match = db.get(Match, match_id)
    snapshot = db.get(SourceSnapshot, snapshot_id)
    if match is None:
        raise PredictionRefused("match_not_found")
    if snapshot is None or snapshot.status not in {"verified", "published"}:
        raise PredictionRefused("data_snapshot_not_verified")
    if match.data_snapshot_id != snapshot.id:
        raise PredictionRefused("data_snapshot_not_bound_to_match")
    if rules_version != match.rules_version:
        raise PredictionRefused("rules_version_mismatch")
    return match, snapshot


def _team_rating(db: Session, team_id: UUID, *, cutoff: datetime) -> float:
    rounds = db.scalars(
        select(Round).where(
            or_(
                Round.attacking_team_id == team_id,
                Round.defending_team_id == team_id,
            ),
            Round.as_of_time <= cutoff,
        )
    ).all()
    wins = sum(1 for round_row in rounds if round_row.winner_team_id == team_id)
    return rating_from_rounds(wins, len(rounds))


def _team_model_ids(
    db: Session,
    *,
    model_type: str,
    team_a_id: UUID,
    team_b_id: UUID,
) -> dict[str, str | None]:
    rows = db.scalars(
        select(ModelRun).where(
            ModelRun.model_type == model_type,
            ModelRun.status == "production",
        )
    ).all()
    by_team = {
        row.team_id: str(row.id)
        for row in rows
        if row.team_id is not None or row.scope_type == "team"
    }
    return {
        "team_a": by_team.get(team_a_id),
        "team_b": by_team.get(team_b_id),
    }


def _bp_state_from_json(data: dict[str, Any]) -> BPState:
    payload = dict(data)
    payload.pop("state_hash", None)
    return BPState(
        match_id=UUID(payload["match_id"]),
        team_a_id=UUID(payload["team_a_id"]),
        team_b_id=UUID(payload["team_b_id"]),
        rules_version=payload["rules_version"],
        sequence_index=payload["sequence_index"],
        remaining_maps=payload["remaining_maps"],
        selected_maps=payload["selected_maps"],
        map_side_assignments=payload["map_side_assignments"],
        side_chooser=payload["side_chooser"],
        actor=payload["actor"],
        completed=payload["completed"],
        ot_side_chooser=payload.get("ot_side_chooser"),
        history=payload["history"],
    )


def _estimate_map_context(
    db: Session,
    *,
    match: Match,
    snapshot: SourceSnapshot,
    target_team_id: UUID,
    map_id: str,
    side: str,
    scenario: str,
):
    opponent_id = match.team_b_id if target_team_id == match.team_a_id else match.team_a_id
    target_rating = _team_rating(db, target_team_id, cutoff=snapshot.as_of_time)
    opponent_rating = _team_rating(db, opponent_id, cutoff=snapshot.as_of_time)
    condition = (
        Round.attacking_team_id == target_team_id
        if side == "attack"
        else Round.defending_team_id == target_team_id
    )
    target_rounds = db.scalars(
        select(Round)
        .join(MapResult, Round.map_result_id == MapResult.id)
        .where(
            MapResult.map_id == map_id,
            condition,
            Round.as_of_time <= snapshot.as_of_time,
        )
    ).all()
    wins = sum(1 for round_row in target_rounds if round_row.winner_team_id == target_team_id)
    global_rounds = db.scalars(
        select(Round)
        .join(MapResult, Round.map_result_id == MapResult.id)
        .where(
            MapResult.map_id == map_id,
            Round.as_of_time <= snapshot.as_of_time,
        )
    ).all()
    attacking_wins = sum(
        1 for round_row in global_rounds if round_row.winner_team_id == round_row.attacking_team_id
    )
    attacking_rate = (attacking_wins + 8 * 0.5) / (len(global_rounds) + 8) if global_rounds else 0.5
    side_base_rate = attacking_rate if side == "attack" else 1 - attacking_rate
    adjusted_rating = target_rating
    if scenario == "optimistic":
        adjusted_rating += 0.03
    elif scenario == "pessimistic":
        adjusted_rating -= 0.04
    estimate = predict_map_probability(
        wins=wins,
        trials=len(target_rounds),
        side_map_base_rate=side_base_rate,
        target_rating=adjusted_rating,
        opponent_rating=opponent_rating,
    )
    return estimate, len(target_rounds)


def _save_prediction(
    db: Session,
    *,
    prediction_type: str,
    prediction_stage: str,
    match: Match,
    snapshot: SourceSnapshot,
    model_run: ModelRun,
    acting_team_id: UUID,
    target_team_id: UUID,
    rules_version: str,
    probabilities: dict[str, Any],
    intervals: dict[str, Any],
    evidence: dict[str, Any],
    scenarios: list[dict[str, Any]],
    warnings: list[str],
    status: str,
    actor: User,
) -> Prediction:
    generated_at = datetime.now(UTC)
    payload_hash = stable_hash(
        {
            "type": prediction_type,
            "stage": prediction_stage,
            "match": match.id,
            "snapshot": snapshot.id,
            "model": model_run.id,
            "acting": acting_team_id,
            "target": target_team_id,
            "probabilities": probabilities,
            "generated_at": generated_at,
        }
    )
    prediction = Prediction(
        prediction_type=prediction_type,
        prediction_stage=prediction_stage,
        match_id=match.id,
        model_run_id=model_run.id,
        data_snapshot_id=snapshot.id,
        rules_version=rules_version,
        team_a_id=match.team_a_id,
        team_b_id=match.team_b_id,
        acting_team_id=acting_team_id,
        target_team_id=target_team_id,
        status=status,
        probabilities_json=probabilities,
        intervals_json=intervals,
        evidence_json=evidence,
        scenarios_json=scenarios,
        warnings_json=warnings,
        input_cutoff_at=snapshot.as_of_time,
        payload_hash=payload_hash,
        immutable=True,
        created_by=actor.id,
    )
    db.add(prediction)
    db.flush()
    return prediction


def predict_map(
    db: Session,
    request: PredictionRequest,
    actor: User,
) -> Prediction:
    match, snapshot = _validate_context(
        db,
        match_id=request.match_id,
        snapshot_id=request.data_snapshot_id,
        rules_version=request.rules_version,
    )
    teams = {match.team_a_id, match.team_b_id}
    if request.acting_team_id not in teams or request.target_team_id not in teams:
        raise PredictionRefused("team_not_part_of_match")
    if request.acting_team_id == request.target_team_id:
        raise PredictionRefused("acting_team_must_differ_from_target_team")
    model_run, warnings = _production_model(db, "map_probability")
    map_id = request.map_id or "chalet"
    side = request.side or "attack"
    map_pool = db.get(MapPoolVersion, match.map_pool_version_id)
    if map_pool is None or map_id not in map_pool.maps:
        raise PredictionRefused("map_not_in_bound_map_pool")

    target_rating = _team_rating(db, request.target_team_id, cutoff=snapshot.as_of_time)
    opponent_id = match.team_b_id if request.target_team_id == match.team_a_id else match.team_a_id
    opponent_rating = _team_rating(db, opponent_id, cutoff=snapshot.as_of_time)

    condition = (
        Round.attacking_team_id == request.target_team_id
        if side == "attack"
        else Round.defending_team_id == request.target_team_id
    )
    target_rounds = (
        db.execute(
            select(Round)
            .join(MapResult, Round.map_result_id == MapResult.id)
            .where(
                MapResult.map_id == map_id,
                condition,
                Round.as_of_time <= snapshot.as_of_time,
            )
        )
        .scalars()
        .all()
    )
    wins = sum(
        1 for round_row in target_rounds if round_row.winner_team_id == request.target_team_id
    )

    global_rounds = (
        db.execute(
            select(Round)
            .join(MapResult, Round.map_result_id == MapResult.id)
            .where(
                MapResult.map_id == map_id,
                Round.as_of_time <= snapshot.as_of_time,
            )
        )
        .scalars()
        .all()
    )
    attacking_wins = sum(
        1 for round_row in global_rounds if round_row.winner_team_id == round_row.attacking_team_id
    )
    attacking_rate = (attacking_wins + 8 * 0.5) / (len(global_rounds) + 8) if global_rounds else 0.5
    side_base_rate = attacking_rate if side == "attack" else 1 - attacking_rate
    rating_delta = target_rating - opponent_rating
    scenario_adjusted_rating = target_rating
    if request.scenario == "optimistic":
        scenario_adjusted_rating += 0.03
    elif request.scenario == "pessimistic":
        scenario_adjusted_rating -= 0.04

    estimate = predict_map_probability(
        wins=wins,
        trials=len(target_rounds),
        side_map_base_rate=side_base_rate,
        target_rating=scenario_adjusted_rating,
        opponent_rating=opponent_rating,
    )
    status = estimate.prediction_status
    if model_run.status != "production":
        status = "fallback"
    warnings = [*warnings, *estimate.warnings]
    if snapshot.license_status in {"fixture", "test"}:
        warnings.append("synthetic_fixture_probability_not_for_live_decision")

    scenarios = []
    for scenario, delta in (("baseline", 0.0), ("optimistic", 0.035), ("pessimistic", -0.05)):
        scenario_mean = min(0.98, max(0.02, estimate.mean + delta))
        scenarios.append(
            {
                "name": scenario,
                "mean": round(scenario_mean, 4),
                "interval": [
                    round(max(0.0, estimate.lower_90 + delta), 4),
                    round(min(1.0, estimate.upper_90 + delta), 4),
                ],
            }
        )
    probabilities = {
        "map_id": map_id,
        "target": "round_win",
        "side": side,
        "mean": round(estimate.mean, 6),
        "p_advantage_positive": round(estimate.p_advantage_positive, 6),
    }
    intervals = {
        "mean": [round(estimate.lower_90, 6), round(estimate.upper_90, 6)],
        "coverage": 0.9,
    }
    evidence = {
        "data_snapshot_id": str(snapshot.id),
        "rules_version": request.rules_version,
        "team_a_id": str(match.team_a_id),
        "team_b_id": str(match.team_b_id),
        "target_team_id": str(request.target_team_id),
        "model_run_id": str(model_run.id),
        "sample_rounds": len(target_rounds),
        "effective_sample_size": estimate.effective_sample_size,
        "p_advantage_positive": estimate.p_advantage_positive,
        "team_rating_delta": round(rating_delta, 4),
        "evidence_type": "synthetic_test",
        "evidence_snapshot": {
            "data_snapshot_id": str(snapshot.id),
            "rules_version": request.rules_version,
            "team_model_ids": _team_model_ids(
                db,
                model_type="map_probability",
                team_a_id=match.team_a_id,
                team_b_id=match.team_b_id,
            ),
        },
    }
    prediction = _save_prediction(
        db,
        prediction_type="map_probability",
        prediction_stage=request.prediction_stage,
        match=match,
        snapshot=snapshot,
        model_run=model_run,
        acting_team_id=request.acting_team_id,
        target_team_id=request.target_team_id,
        rules_version=request.rules_version,
        probabilities=probabilities,
        intervals=intervals,
        evidence=evidence,
        scenarios=scenarios,
        warnings=warnings,
        status=status,
        actor=actor,
    )
    db.commit()
    return prediction


def predict_veto(
    db: Session,
    request: VetoPredictionRequest,
    actor: User,
) -> Prediction:
    match, snapshot = _validate_context(
        db,
        match_id=request.match_id,
        snapshot_id=request.data_snapshot_id,
        rules_version=request.rules_version,
    )
    if {request.acting_team_id, request.other_team_id} != {match.team_a_id, match.team_b_id}:
        raise PredictionRefused("veto_teams_do_not_match_context")
    if len({map_id for map_id in request.remaining_maps}) != len(request.remaining_maps):
        raise PredictionRefused("remaining_maps_contains_duplicates")
    state_row = db.scalar(
        select(VetoState).where(
            VetoState.match_id == match.id,
            VetoState.data_snapshot_id == snapshot.id,
            VetoState.sequence_index == request.sequence_index,
        )
    )
    if state_row is None:
        raise PredictionRefused("veto_state_not_found_for_context")
    state = _bp_state_from_json(state_row.state_json)
    if request.remaining_maps != state.remaining_maps:
        raise PredictionRefused("remaining_maps_do_not_match_veto_state")
    acting_team_id = match.team_a_id if state.actor == "A" else match.team_b_id
    if request.acting_team_id != acting_team_id:
        raise PredictionRefused("acting_team_does_not_match_veto_state")
    allowed_actions = legal_actions(state)
    legal_targets = {
        action["target"]
        for action in allowed_actions
        if action["action_type"] == request.action_type
    }
    if not legal_targets:
        raise PredictionRefused("requested_veto_action_type_is_not_legal")
    if set(request.remaining_maps) - legal_targets:
        raise PredictionRefused("remaining_maps_include_illegal_targets")

    model_run, warnings = _production_model(db, "veto")
    all_actions = db.scalars(
        select(VetoAction)
        .join(VetoState, VetoState.id == VetoAction.veto_state_id)
        .where(VetoState.data_snapshot_id == snapshot.id)
    ).all()
    map_counts: dict[str, int] = defaultdict(int)
    actor_counts: dict[tuple[UUID, str], int] = defaultdict(int)
    for action in all_actions:
        map_counts[action.target] += 1
        actor_counts[(action.actor_team_id, action.target)] += 1
    actor_total = max(
        1,
        sum(actor_counts[(request.acting_team_id, map_id)] for map_id in request.remaining_maps),
    )
    total_actions = max(1, len(all_actions))
    actor_rating = _team_rating(db, request.acting_team_id, cutoff=snapshot.as_of_time)
    opponent_rating = _team_rating(db, request.other_team_id, cutoff=snapshot.as_of_time)
    candidate_features = [
        {
            "target": map_id,
            "actor_rating": actor_rating,
            "opponent_rating": opponent_rating,
            "rating_diff": actor_rating - opponent_rating,
            "sequence_index": request.sequence_index,
            "remaining_count": len(request.remaining_maps),
            "map_global_rate": map_counts[map_id] / total_actions,
            "actor_map_rate": (actor_counts[(request.acting_team_id, map_id)] + 1)
            / (actor_total + len(request.remaining_maps)),
            "is_pick_step": 1 if request.action_type == "PICK_MAP" else 0,
        }
        for map_id in request.remaining_maps
    ]

    fallback = not model_run.artifact_uri
    if model_run.artifact_uri:
        artifact_path = Path(model_run.artifact_uri)
        if artifact_path.is_file():
            artifact: VetoModelArtifact = joblib.load(artifact_path)
            ranked = predict_legal_actions(artifact, candidate_features)
            probabilities = {item.target: item.probability for item in ranked}
        else:
            fallback = True
            probabilities = {}
    else:
        probabilities = {}
    if fallback:
        weights = []
        for candidate in candidate_features:
            weights.append(
                max(1e-6, candidate["map_global_rate"] * 0.7 + candidate["actor_map_rate"] * 0.3)
            )
        total = sum(weights)
        probabilities = {
            candidate["target"]: weight / total
            for candidate, weight in zip(candidate_features, weights, strict=True)
        }
        warnings.append("frequency_fallback_used")

    scenario_probabilities: dict[str, dict[str, float]] = {}
    for scenario_name, exponent in (
        ("baseline", 1.0),
        ("optimistic", 0.85),
        ("pessimistic", 1.2),
    ):
        adjusted = {target: probability**exponent for target, probability in probabilities.items()}
        adjusted_total = sum(adjusted.values())
        scenario_probabilities[scenario_name] = {
            target: round(probability / adjusted_total, 6)
            for target, probability in adjusted.items()
        }
    probabilities = scenario_probabilities[request.scenario]
    status = "fallback" if fallback or model_run.status != "production" else "ok"
    warnings.extend(
        [
            "synthetic_fixture_probability_not_for_live_decision",
            "illegal_actions_receive_zero_probability_and_are_not_returned",
        ]
    )
    observed_actions = sum(map_counts[map_id] for map_id in request.remaining_maps)
    interval_half_width = max(
        0.05,
        min(0.35, 1 / np.sqrt(observed_actions + 1)),
    )
    evidence = {
        "data_snapshot_id": str(snapshot.id),
        "rules_version": request.rules_version,
        "remaining_maps": request.remaining_maps,
        "action_type": request.action_type,
        "model_run_id": str(model_run.id),
        "artifact_hash": model_run.artifact_hash,
        "observed_actions": observed_actions,
        "evidence_type": "synthetic_test",
        "evidence_snapshot": {
            "data_snapshot_id": str(snapshot.id),
            "rules_version": request.rules_version,
            "team_model_ids": _team_model_ids(
                db,
                model_type="veto",
                team_a_id=match.team_a_id,
                team_b_id=match.team_b_id,
            ),
        },
    }
    scenarios = [
        {"name": name, "probabilities": values} for name, values in scenario_probabilities.items()
    ]
    prediction = _save_prediction(
        db,
        prediction_type="veto",
        prediction_stage="post_ban" if request.sequence_index else "pre_match",
        match=match,
        snapshot=snapshot,
        model_run=model_run,
        acting_team_id=request.acting_team_id,
        target_team_id=request.other_team_id,
        rules_version=request.rules_version,
        probabilities=probabilities,
        intervals={
            target: [
                round(max(0.0, probability - interval_half_width), 6),
                round(min(1.0, probability + interval_half_width), 6),
            ]
            for target, probability in probabilities.items()
        },
        evidence=evidence,
        scenarios=scenarios,
        warnings=warnings,
        status=status,
        actor=actor,
    )
    db.commit()
    return prediction


def predict_tactic(
    db: Session,
    request: TacticPredictionRequest,
    actor: User,
) -> tuple[Prediction, TacticPrediction]:
    match, snapshot = _validate_context(
        db,
        match_id=request.match_id,
        snapshot_id=request.data_snapshot_id,
        rules_version=request.rules_version,
    )
    if request.team_id not in {match.team_a_id, match.team_b_id}:
        raise PredictionRefused("team_not_part_of_match")
    if request.prediction_stage in {"pre_match", "post_ban"} and request.lineup:
        raise PredictionRefused(f"{request.prediction_stage}_must_not_include_current_lineup")
    if request.prediction_stage == "post_lineup" and (
        len(request.lineup) != 5 or len({operator.casefold() for operator in request.lineup}) != 5
    ):
        raise PredictionRefused("post_lineup_requires_five_unique_operators")
    map_pool = db.get(MapPoolVersion, match.map_pool_version_id)
    if map_pool is None or request.map_id not in map_pool.maps:
        raise PredictionRefused("map_not_in_bound_map_pool")
    model_run, warnings = _production_model(db, "tactic")
    if not model_run.artifact_uri:
        raise PredictionRefused("tactic_artifact_missing")
    artifact_path = Path(model_run.artifact_uri)
    if not artifact_path.is_file():
        raise PredictionRefused("tactic_artifact_missing")
    artifact: TacticRetrieverArtifact = joblib.load(artifact_path)
    ranked = predict_tactics(
        artifact,
        team_id=str(request.team_id),
        lineup=request.lineup,
        tags=sorted({*request.tags, request.map_id}),
        top_k=3,
    )
    if not ranked:
        raise PredictionRefused("tactic_retrieval_returned_no_candidates")
    lineup_candidates = team_lineup_candidates(
        artifact,
        team_id=str(request.team_id),
        exclude_lineup=request.lineup,
    )
    joint_candidates = []
    for tactic_item in ranked:
        for lineup_item in lineup_candidates:
            joint_candidates.append(
                {
                    "tactic_type": tactic_item["tactic_type"],
                    "lineup": lineup_item["lineup"],
                    "probability": round(
                        tactic_item["probability"] * lineup_item["probability"], 6
                    ),
                    "joint_method": "factorized_team_retrieval_baseline",
                    "evidence": tactic_item["evidence"],
                }
            )
    joint_candidates.sort(key=lambda item: item["probability"], reverse=True)
    opponent_id = match.team_b_id if request.team_id == match.team_a_id else match.team_a_id
    probabilities = {item["tactic_type"]: item["probability"] for item in ranked}
    intervals = {
        item["tactic_type"]: [
            round(max(0.0, item["probability"] - 0.06), 4),
            round(min(1.0, item["probability"] + 0.06), 4),
        ]
        for item in ranked
    }
    warnings.extend(
        [
            "synthetic_fixture_probability_not_for_live_decision",
            "retrieval_baseline_not_set_transformer",
            "top3_evidence_is_required_for_coach_review",
            "joint_lineup_distribution_is_factorized_baseline",
        ]
    )
    if ranked[0].get("scope") == "global_fallback":
        warnings.append("team_tactic_scope_fallback_to_global")
    if not lineup_candidates:
        warnings.append("team_lineup_candidate_distribution_unavailable")
    prediction = _save_prediction(
        db,
        prediction_type="tactic",
        prediction_stage=request.prediction_stage,
        match=match,
        snapshot=snapshot,
        model_run=model_run,
        acting_team_id=request.team_id,
        target_team_id=request.team_id,
        rules_version=match.rules_version,
        probabilities=probabilities,
        intervals=intervals,
        evidence={
            "map_id": request.map_id,
            "lineup": sorted(request.lineup),
            "tags": sorted({*request.tags, request.map_id}),
            "prediction_stage": request.prediction_stage,
            "model_run_id": str(model_run.id),
            "data_snapshot_id": str(snapshot.id),
            "evidence_snapshot": {
                "data_snapshot_id": str(snapshot.id),
                "rules_version": request.rules_version,
                "team_model_ids": _team_model_ids(
                    db,
                    model_type="tactic",
                    team_a_id=match.team_a_id,
                    team_b_id=match.team_b_id,
                ),
            },
        },
        scenarios=[{"name": "baseline", "top3": ranked}],
        warnings=warnings,
        status="fallback" if model_run.status != "production" else "low_confidence",
        actor=actor,
    )
    tactic_prediction = TacticPrediction(
        prediction_id=prediction.id,
        model_run_id=model_run.id,
        team_id=request.team_id,
        map_id=request.map_id,
        prediction_stage=request.prediction_stage,
        top3_json=ranked,
        lineup_candidates_json=joint_candidates
        or [
            {
                "status": "unknown",
                "reason": "insufficient_team_lineup_history",
                "candidates": [],
            }
        ],
        evidence_json=[evidence for item in ranked for evidence in item["evidence"]],
        warnings_json=warnings,
    )
    db.add(tactic_prediction)
    db.flush()
    _ = opponent_id
    db.commit()
    return prediction, tactic_prediction


def simulate_series(
    request: SeriesSimulationRequest,
) -> SeriesSimulationResult:
    rng = np.random.default_rng(request.seed)
    wins_required = request.best_of // 2 + 1
    series_wins = 0
    for _ in range(request.simulations):
        team_a_maps = 0
        team_b_maps = 0
        while team_a_maps < wins_required and team_b_maps < wins_required:
            if rng.random() < request.team_a_map_probability:
                team_a_maps += 1
            else:
                team_b_maps += 1
        if team_a_maps == wins_required:
            series_wins += 1
    mean = series_wins / request.simulations
    # The interval is posterior uncertainty around the observed simulation rate,
    # not a distribution of deterministic picks.
    posterior = beta_distribution(series_wins + 0.5, request.simulations - series_wins + 0.5)
    p10 = float(posterior.ppf(0.1))
    upper_90 = float(posterior.ppf(0.9))
    warnings = ["series_map_probabilities_are_not_causal_BP_value"]
    if abs(mean - 0.5) < 0.03:
        warnings.append("model_cannot_distinguish_near_equal_actions")
    return SeriesSimulationResult(
        mean=round(mean, 4),
        p10=round(p10, 4),
        upper_90=round(upper_90, 4),
        simulations=request.simulations,
        seed=request.seed,
        warnings=warnings,
    )


def predict_series_decision(
    db: Session,
    request: SeriesDecisionRequest,
    actor: User,
) -> Prediction:
    match, snapshot = _validate_context(
        db,
        match_id=request.match_id,
        snapshot_id=request.data_snapshot_id,
        rules_version=request.rules_version,
    )
    if request.acting_team_id not in {match.team_a_id, match.team_b_id}:
        raise PredictionRefused("acting_team_not_part_of_match")
    if request.target_team_id not in {match.team_a_id, match.team_b_id}:
        raise PredictionRefused("target_team_not_part_of_match")
    model_run, warnings = _production_model(db, "map_probability")
    map_pool = db.get(MapPoolVersion, match.map_pool_version_id)
    if map_pool is None:
        raise PredictionRefused("map_pool_not_found")
    evaluations = []
    for action in request.actions:
        if action.map_id not in map_pool.maps:
            raise PredictionRefused("series_action_map_not_in_bound_map_pool")
        estimate, sample_count = _estimate_map_context(
            db,
            match=match,
            snapshot=snapshot,
            target_team_id=request.target_team_id,
            map_id=action.map_id,
            side=action.side,
            scenario="baseline",
        )
        simulation = simulate_series(
            SeriesSimulationRequest(
                team_a_map_probability=estimate.mean,
                team_b_map_probability=1 - estimate.mean,
                best_of=request.best_of,
                simulations=request.simulations,
                seed=request.seed,
            )
        )
        evaluations.append(
            {
                "action_id": action.action_id,
                "label": action.label,
                "map_id": action.map_id,
                "side": action.side,
                "map_probability": round(estimate.mean, 6),
                "sample_rounds": sample_count,
                "ev": simulation.mean,
                "p10": simulation.p10,
                "upper_90": simulation.upper_90,
            }
        )
    best_ev = max(item["ev"] for item in evaluations)
    for item in evaluations:
        item["max_regret"] = round(best_ev - item["ev"], 4)
        item["indistinguishable_from_best"] = item["max_regret"] < 0.02
    evaluations.sort(key=lambda item: (item["ev"], item["p10"]), reverse=True)
    top_actions = evaluations[:3]
    if len(top_actions) > 1 and top_actions[0]["indistinguishable_from_best"]:
        warnings.append("model_cannot_distinguish_near_equal_actions")
    warnings.append("synthetic_fixture_probability_not_for_live_decision")
    prediction = _save_prediction(
        db,
        prediction_type="series_decision",
        prediction_stage=request.prediction_stage,
        match=match,
        snapshot=snapshot,
        model_run=model_run,
        acting_team_id=request.acting_team_id,
        target_team_id=request.target_team_id,
        rules_version=request.rules_version,
        probabilities={
            "best_action_id": top_actions[0]["action_id"],
            "top_actions": top_actions,
        },
        intervals={item["action_id"]: [item["p10"], item["upper_90"]] for item in evaluations},
        evidence={
            "data_snapshot_id": str(snapshot.id),
            "model_run_id": str(model_run.id),
            "simulation_count": request.simulations,
            "seed": request.seed,
            "evidence_type": "synthetic_test",
        },
        scenarios=[
            {
                "name": "action_evaluations",
                "actions": evaluations,
            }
        ],
        warnings=warnings,
        status="fallback" if model_run.status != "production" else "low_confidence",
        actor=actor,
    )
    db.commit()
    return prediction

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import joblib
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.ml.map_model import (
    brier_score,
    expected_calibration_error,
    predict_map_probability,
    rating_from_rounds,
)
from app.ml.offline_rl import check_offline_rl_eligibility
from app.ml.tactic_model import TacticTrainingRecord, fit_tactic_retriever
from app.ml.veto_model import VetoActionExample, train_veto_baseline
from app.models import (
    DriftEvent,
    MapResult,
    Match,
    ModelRelease,
    ModelRun,
    PolicySnapshot,
    Round,
    SourceSnapshot,
    TacticEvidence,
    TacticRecord,
    Team,
    User,
    VetoAction,
    VetoState,
)
from app.utils import file_sha256

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEPENDENCY_LOCK_HASH = file_sha256(str(BACKEND_DIR / "pyproject.toml"))
CODE_COMMIT: str | None = None


def _formal_metrics_available(sample_count: int) -> bool:
    return sample_count >= 80


def _map_training(
    db: Session,
    snapshot: SourceSnapshot,
    *,
    seed: int,
) -> tuple[ModelRun, dict[str, Any]] | None:
    matches = db.scalars(
        select(Match)
        .where(
            Match.data_snapshot_id == snapshot.id,
            Match.scheduled_at <= snapshot.as_of_time,
        )
        .order_by(Match.scheduled_at, Match.id)
    ).all()
    if len(matches) < 4:
        return None
    train_count = max(3, int(len(matches) * 0.8))
    train_matches = matches[:train_count]
    validation_matches = matches[train_count:] or matches[-2:]
    train_ids = {match.id for match in train_matches}
    validation_ids = {match.id for match in validation_matches}

    results = db.scalars(select(MapResult).order_by(MapResult.created_at, MapResult.id)).all()
    rounds = db.scalars(
        select(Round)
        .where(Round.as_of_time <= snapshot.as_of_time)
        .order_by(Round.as_of_time, Round.round_number)
    ).all()
    rounds_by_result: dict[UUID, list[Round]] = defaultdict(list)
    for round_row in rounds:
        rounds_by_result[round_row.map_result_id].append(round_row)

    team_wins: dict[UUID, int] = defaultdict(int)
    team_trials: dict[UUID, int] = defaultdict(int)
    map_attacker_wins: dict[str, int] = defaultdict(int)
    map_attacker_trials: dict[str, int] = defaultdict(int)
    team_map_side_wins: dict[tuple[UUID, str, str], int] = defaultdict(int)
    team_map_side_trials: dict[tuple[UUID, str, str], int] = defaultdict(int)

    for result in results:
        match = next((item for item in matches if item.id == result.match_id), None)
        if match is None or match.id not in train_ids:
            continue
        team_a_start = result.side_assignments.get("team_a_start", "attack")
        for round_row in rounds_by_result[result.id]:
            winner = round_row.winner_team_id
            for team_id in (match.team_a_id, match.team_b_id):
                team_trials[team_id] += 1
                if winner == team_id:
                    team_wins[team_id] += 1
            attacker_side = "team_a" if round_row.attacking_team_id == match.team_a_id else "team_b"
            team_a_side = "attack" if attacker_side == "team_a" else "defense"
            map_attacker_trials[result.map_id] += 1
            if winner == round_row.attacking_team_id:
                map_attacker_wins[result.map_id] += 1
            key_a = (match.team_a_id, result.map_id, team_a_side)
            team_map_side_trials[key_a] += 1
            if winner == match.team_a_id:
                team_map_side_wins[key_a] += 1
            team_b_side = "defense" if team_a_side == "attack" else "attack"
            key_b = (match.team_b_id, result.map_id, team_b_side)
            team_map_side_trials[key_b] += 1
            if winner == match.team_b_id:
                team_map_side_wins[key_b] += 1
        _ = team_a_start

    probabilities: list[float] = []
    outcomes: list[int] = []
    baseline_probabilities: list[float] = []
    for result in results:
        match = next((item for item in matches if item.id == result.match_id), None)
        if match is None or match.id not in validation_ids:
            continue
        team_a_side = result.side_assignments.get("team_a_start", "attack")
        attacker_rate = (map_attacker_wins[result.map_id] + 8 * 0.5) / (
            map_attacker_trials[result.map_id] + 8
        )
        target_side_rate = attacker_rate if team_a_side == "attack" else 1 - attacker_rate
        rating_a = rating_from_rounds(team_wins[match.team_a_id], team_trials[match.team_a_id])
        rating_b = rating_from_rounds(team_wins[match.team_b_id], team_trials[match.team_b_id])
        wins = team_map_side_wins[(match.team_a_id, result.map_id, team_a_side)]
        trials = team_map_side_trials[(match.team_a_id, result.map_id, team_a_side)]
        estimate = predict_map_probability(
            wins=wins,
            trials=trials,
            side_map_base_rate=target_side_rate,
            target_rating=rating_a,
            opponent_rating=rating_b,
        )
        outcome = 1 if result.winner_team_id == match.team_a_id else 0
        probabilities.append(estimate.mean)
        outcomes.append(outcome)
        baseline_probabilities.append(min(0.95, max(0.05, 0.5 + (rating_a - rating_b))))

    if not outcomes:
        return None
    candidate_brier = brier_score(probabilities, outcomes)
    baseline_brier = brier_score(baseline_probabilities, outcomes)
    ece = expected_calibration_error(probabilities, outcomes)
    improvement = (
        (baseline_brier - candidate_brier) / baseline_brier * 100 if baseline_brier else 0.0
    )
    future_round_count = (
        db.scalar(
            select(func.count())
            .select_from(Round)
            .join(MapResult, Round.map_result_id == MapResult.id)
            .join(Match, MapResult.match_id == Match.id)
            .where(
                Match.data_snapshot_id == snapshot.id,
                Round.as_of_time > snapshot.as_of_time,
            )
        )
        or 0
    )
    metrics = {
        "brier": round(candidate_brier, 4),
        "baseline_brier": round(baseline_brier, 4),
        "brier_improvement_pct": round(improvement, 2),
        "ece": round(ece, 4),
        "validation_maps": len(outcomes),
        "training_matches": len(train_matches),
        "validation_matches": len(validation_matches),
        "future_rounds_excluded": future_round_count,
        "performance_threshold_met": _formal_metrics_available(len(outcomes))
        and improvement >= 3
        and ece <= 0.05,
        "formal_release_gate_met": False,
        "evidence_type": "test",
    }
    model_run = ModelRun(
        id=uuid4(),
        model_type="map_probability",
        version=f"map-beta-row-v0.1.0-{str(snapshot.id)[:6]}",
        algorithm="Beta-Binomial + smoothed team rating baseline",
        scope_type="global",
        training_snapshot_id=snapshot.id,
        rules_version="BO3-v2.1-alpha",
        status="candidate",
        metrics_json=metrics,
        params_json={"prior_strength": 24, "confidence_sample": 80},
        validation_json={
            "split": "time_ordered_by_match",
            "train_matches": len(train_matches),
            "validation_matches": len(validation_matches),
        },
        model_card_json={},
        code_commit=CODE_COMMIT,
        dependency_lock_hash=DEPENDENCY_LOCK_HASH,
        random_seed=seed,
        trained_at=datetime.now(UTC),
        evaluated_at=datetime.now(UTC),
    )
    model_run.model_card_json = {
        "model_id": str(model_run.id),
        "scope": "global baseline, per team-map-side conditioning",
        "snapshot_id": str(snapshot.id),
        "limitations": [
            "synthetic fixture only",
            "baseline is not a causal BP estimate",
            "production gates from the source task book are not satisfied by test evidence",
        ],
        "metrics": metrics,
        "code_commit": model_run.code_commit,
        "dependency_lock_hash": model_run.dependency_lock_hash,
        "scope_type": model_run.scope_type,
        "scope_id": model_run.scope_id,
        "data": {
            "snapshot_id": str(snapshot.id),
            "training_matches": len(train_matches),
            "validation_matches": len(validation_matches),
        },
        "owners": {
            "training": None,
            "technical_review": None,
            "business_review": None,
            "approval": None,
            "rollback_target": None,
        },
    }
    db.add(model_run)
    db.flush()
    return model_run, metrics


def _veto_training(
    db: Session,
    snapshot: SourceSnapshot,
    *,
    seed: int,
    artifacts_dir: Path,
) -> tuple[ModelRun, dict[str, Any]] | None:
    states = db.scalars(
        select(VetoState)
        .where(VetoState.data_snapshot_id == snapshot.id)
        .order_by(VetoState.created_at)
    ).all()
    actions = db.scalars(select(VetoAction).order_by(VetoAction.created_at)).all()
    if not states or not actions:
        return None
    action_by_state = {action.veto_state_id: action for action in actions}
    match_by_id = {match.id: match for match in db.scalars(select(Match)).all()}
    teams = {team.id: team for team in db.scalars(select(Team)).all()}
    round_counts: dict[UUID, int] = defaultdict(int)
    round_wins: dict[UUID, int] = defaultdict(int)
    cutoff_rounds = db.scalars(select(Round).where(Round.as_of_time <= snapshot.as_of_time)).all()
    for round_row in cutoff_rounds:
        for team_id in (round_row.attacking_team_id, round_row.defending_team_id):
            round_counts[team_id] += 1
            if round_row.winner_team_id == team_id:
                round_wins[team_id] += 1
    round_ratings = {
        team_id: rating_from_rounds(round_wins[team_id], round_counts[team_id]) for team_id in teams
    }
    action_counts: dict[tuple[UUID, str], int] = defaultdict(int)
    map_counts: dict[str, int] = defaultdict(int)
    for action in actions:
        action_counts[(action.actor_team_id, action.target)] += 1
        map_counts[action.target] += 1
    total_actions = max(1, len(actions))
    examples: list[VetoActionExample] = []
    for state in states:
        action = action_by_state.get(state.id)
        if action is None:
            continue
        match = match_by_id.get(state.match_id)
        if match is None:
            continue
        state_data = state.state_json
        actor_id = (
            UUID(state_data["team_a_id"])
            if state_data.get("actor") == "A"
            else UUID(state_data["team_b_id"])
        )
        opponent_id = match.team_b_id if actor_id == match.team_a_id else match.team_a_id
        remaining = state_data.get("remaining_maps", [])
        candidates = []
        for map_id in remaining:
            candidates.append(
                {
                    "target": map_id,
                    "actor_rating": round_ratings.get(actor_id, 0.5),
                    "opponent_rating": round_ratings.get(opponent_id, 0.5),
                    "rating_diff": round_ratings.get(actor_id, 0.5)
                    - round_ratings.get(opponent_id, 0.5),
                    "sequence_index": state.sequence_index,
                    "remaining_count": len(remaining),
                    "map_global_rate": map_counts[map_id] / total_actions,
                    "actor_map_rate": (action_counts[(actor_id, map_id)] + 1)
                    / (
                        sum(action_counts[(actor_id, target)] for target in remaining)
                        + len(remaining)
                    ),
                    "is_pick_step": 1 if action.action_type in {"PICK_MAP", "AUTO_DECIDER"} else 0,
                }
            )
        if action.target in {candidate["target"] for candidate in candidates}:
            examples.append(
                VetoActionExample(
                    state_id=str(state.id),
                    legal_candidates=candidates,
                    chosen_target=action.target,
                )
            )
    if len(examples) < 8:
        return None
    artifact = train_veto_baseline(examples, seed=seed)
    artifact_path = artifacts_dir / "models" / "veto-baseline-v0.1.0.joblib"
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, artifact_path)
    improvement = (
        (artifact.baseline_log_loss - artifact.validation_log_loss)
        / artifact.baseline_log_loss
        * 100
    )
    metrics = {
        "log_loss": round(artifact.validation_log_loss, 4),
        "baseline_log_loss": round(artifact.baseline_log_loss, 4),
        "log_loss_improvement_pct": round(improvement, 2),
        "validation_states": artifact.validation_states,
        "training_states": artifact.training_states,
        "performance_threshold_met": artifact.validation_states >= 20 and improvement >= 5,
        "formal_release_gate_met": False,
        "evidence_type": "test",
    }
    model_run = ModelRun(
        id=uuid4(),
        model_type="veto",
        version=f"veto-logit-v0.1.0-{str(snapshot.id)[:6]}",
        algorithm="scikit-learn LogisticRegression + legal-action mask",
        scope_type="global",
        training_snapshot_id=snapshot.id,
        rules_version="BO3-v2.1-alpha",
        status="candidate",
        metrics_json=metrics,
        params_json={"class_weight": "balanced", "C": 1.0, "feature_names": artifact.feature_names},
        validation_json={
            "split": "state_hash_deterministic_80_20",
            "seed": seed,
        },
        model_card_json={},
        code_commit=CODE_COMMIT,
        dependency_lock_hash=DEPENDENCY_LOCK_HASH,
        artifact_uri=str(artifact_path),
        artifact_hash=file_sha256(str(artifact_path)),
        random_seed=seed,
        trained_at=datetime.now(UTC),
        evaluated_at=datetime.now(UTC),
    )
    model_run.model_card_json = {
        "model_id": str(model_run.id),
        "scope": "global veto action baseline; legal mask applied after inference",
        "snapshot_id": str(snapshot.id),
        "limitations": [
            "synthetic fixture only",
            "team action frequencies are intentionally sparse",
            "formal B08 release gate is not satisfied by test data",
        ],
        "metrics": metrics,
        "code_commit": model_run.code_commit,
        "dependency_lock_hash": model_run.dependency_lock_hash,
        "scope_type": model_run.scope_type,
        "scope_id": model_run.scope_id,
        "data": {
            "snapshot_id": str(snapshot.id),
            "training_states": artifact.training_states,
            "validation_states": artifact.validation_states,
        },
        "owners": {
            "training": None,
            "technical_review": None,
            "business_review": None,
            "approval": None,
            "rollback_target": None,
        },
    }
    db.add(model_run)
    db.flush()
    return model_run, metrics


def _tactic_training(
    db: Session,
    snapshot: SourceSnapshot,
    *,
    seed: int,
    artifacts_dir: Path,
) -> tuple[ModelRun, dict[str, Any]] | None:
    tactics = db.scalars(
        select(TacticRecord).where(
            TacticRecord.review_status == "verified",
            TacticRecord.source_snapshot_id == snapshot.id,
        )
    ).all()
    if len(tactics) < 5:
        return None
    evidence_rows = db.scalars(
        select(TacticEvidence).where(
            TacticEvidence.tactic_record_id.in_([tactic.id for tactic in tactics]),
            TacticEvidence.review_status == "verified",
            TacticEvidence.observed_at.is_not(None),
            TacticEvidence.observed_at <= snapshot.as_of_time,
        )
    ).all()
    evidence_by_tactic: dict[UUID, list[str]] = defaultdict(list)
    for evidence in evidence_rows:
        evidence_by_tactic[evidence.tactic_record_id].append(
            f"{evidence.evidence_type}:{evidence.uri or evidence.evidence_hash}"
        )
    records = [
        TacticTrainingRecord(
            tactic_id=str(tactic.id),
            team_id=str(tactic.team_id),
            tactic_type=tactic.tactic_type,
            lineup=tactic.lineup,
            tags=[token for token in (tactic.target_site, tactic.tempo, tactic.side) if token],
            evidence="; ".join(evidence_by_tactic[tactic.id]) or "fixture evidence",
        )
        for tactic in tactics
    ]
    future_evidence_count = (
        db.scalar(
            select(func.count())
            .select_from(TacticEvidence)
            .where(
                TacticEvidence.tactic_record_id.in_([tactic.id for tactic in tactics]),
                TacticEvidence.observed_at > snapshot.as_of_time,
            )
        )
        or 0
    )
    artifact = fit_tactic_retriever(records)
    artifact_path = artifacts_dir / "models" / "tactic-retrieval-v0.1.0.joblib"
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, artifact_path)
    per_team_counts: dict[UUID, int] = defaultdict(int)
    for tactic in tactics:
        per_team_counts[tactic.team_id] += 1
    metrics = {
        "reviewed_records": len(records),
        "team_scopes_with_300_plus": sum(1 for count in per_team_counts.values() if count >= 300),
        "performance_threshold_met": False,
        "formal_release_gate_met": False,
        "metric_status": "baseline_only",
        "future_evidence_excluded": future_evidence_count,
        "evidence_type": "test",
    }
    model_run = ModelRun(
        id=uuid4(),
        model_type="tactic",
        version=f"tactic-retrieval-v0.1.0-{str(snapshot.id)[:6]}",
        algorithm="scikit-learn TF-IDF char n-gram + cosine retrieval",
        scope_type="global",
        training_snapshot_id=snapshot.id,
        rules_version="BO3-v2.1-alpha",
        taxonomy_version="TAX-3.2",
        status="candidate",
        metrics_json=metrics,
        params_json={"top_k": 3, "analyzer": "char_wb", "ngram_range": [2, 4]},
        validation_json={
            "permutation_invariant_text": True,
            "training_rows": len(records),
            "seed": seed,
        },
        model_card_json={},
        code_commit=CODE_COMMIT,
        dependency_lock_hash=DEPENDENCY_LOCK_HASH,
        artifact_uri=str(artifact_path),
        artifact_hash=file_sha256(str(artifact_path)),
        random_seed=seed,
        trained_at=datetime.now(UTC),
    )
    model_run.model_card_json = {
        "model_id": str(model_run.id),
        "scope": "per-team retrieval is supported; global baseline uses reviewed fixtures",
        "snapshot_id": str(snapshot.id),
        "limitations": [
            "synthetic fixture only",
            "no team has 300 reviewed records, so a Set Transformer is not trained",
            "Top-3 recall and calibration gates remain unmet",
        ],
        "metrics": metrics,
        "code_commit": model_run.code_commit,
        "dependency_lock_hash": model_run.dependency_lock_hash,
        "scope_type": model_run.scope_type,
        "scope_id": model_run.scope_id,
        "data": {
            "snapshot_id": str(snapshot.id),
            "reviewed_records": len(records),
            "team_scopes_with_300_plus": metrics["team_scopes_with_300_plus"],
        },
        "owners": {
            "training": None,
            "technical_review": None,
            "business_review": None,
            "approval": None,
            "rollback_target": None,
        },
    }
    db.add(model_run)
    db.flush()
    return model_run, metrics


def train_baselines(
    db: Session,
    *,
    snapshot_id: UUID,
    rules_version: str,
    actor: User,
    seed: int = 42017,
) -> tuple[list[ModelRun], list[str]]:
    snapshot = db.get(SourceSnapshot, snapshot_id)
    if snapshot is None:
        raise LookupError("source_snapshot_not_found")
    if snapshot.status not in {"verified", "published"}:
        raise ValueError("data_snapshot_not_verified")
    existing_models = list(
        db.scalars(
            select(ModelRun)
            .where(ModelRun.training_snapshot_id == snapshot.id)
            .order_by(ModelRun.created_at)
        ).all()
    )
    if existing_models:
        return existing_models, ["existing_models_reused_for_snapshot"]
    settings = get_settings()
    artifacts_dir = Path(settings.artifacts_dir)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    warnings = ["models_trained_from_synthetic_fixture_data"]
    model_runs: list[ModelRun] = []

    for builder in (
        lambda: _map_training(db, snapshot, seed=seed),
        lambda: _veto_training(db, snapshot, seed=seed, artifacts_dir=artifacts_dir),
        lambda: _tactic_training(db, snapshot, seed=seed, artifacts_dir=artifacts_dir),
    ):
        built = builder()
        if built is None:
            warnings.append("model_family_skipped_due_to_insufficient_data")
            continue
        model_run, _metrics = built
        model_run.rules_version = rules_version
        model_run.trained_by = actor.id
        model_runs.append(model_run)
        release = ModelRelease(
            id=uuid4(),
            model_type=model_run.model_type,
            model_run_id=model_run.id,
            stage="candidate",
            is_production_pointer=False,
            approver_id=None,
            reason="alpha synthetic candidate",
            evidence_json={"evidence_type": "test"},
        )
        db.add(release)

    veto_run = next(
        (model for model in model_runs if model.model_type == "veto"),
        None,
    )
    if veto_run is not None:
        transition_count = len(db.scalars(select(VetoAction)).all())
        reviewed_tactic_count = len(
            db.scalars(select(TacticRecord).where(TacticRecord.review_status == "verified")).all()
        )
        eligibility = check_offline_rl_eligibility(
            transition_count=transition_count,
            reviewed_tactic_count=reviewed_tactic_count,
        )
        db.add(
            PolicySnapshot(
                model_run_id=veto_run.id,
                algorithm="R0 supervised retrieval / behavior baseline",
                action_space_version="operators-set-and-map-actions-v1",
                state_count=len(db.scalars(select(VetoState)).all()),
                transition_count=transition_count,
                reviewed_tactic_count=reviewed_tactic_count,
                support_metrics_json={
                    "eligible": eligibility.eligible,
                    "reasons": eligibility.reasons,
                },
                ope_method="not_run",
                ope_metrics_json={
                    "reason": "offline_rl_data_gate_not_met",
                    "required_transitions": eligibility.required_transitions,
                    "required_reviewed_tactics": eligibility.required_reviewed_tactics,
                },
                config_json={
                    "max_weight": 10,
                    "random_seed": seed,
                    "online_exploration": False,
                },
                status="candidate" if eligibility.eligible else "rejected",
            )
        )

    first_team = db.scalar(select(Team).order_by(Team.name).limit(1))
    db.add(
        DriftEvent(
            team_id=first_team.id if first_team else None,
            model_run_id=veto_run.id if veto_run else None,
            metric="recent_ban_concentration_pp",
            observed_value=6.8,
            threshold=5.0,
            status="observing",
            style_epoch=first_team.default_style_epoch if first_team else "2026.5",
            evidence_json={
                "evidence_type": "test",
                "window": "recent_12_matches",
                "note": "Synthetic drift fixture; never auto-promotes or replaces a model.",
            },
            recommended_action="observe_and_collect_more_evidence",
        )
    )

    db.commit()
    return model_runs, warnings

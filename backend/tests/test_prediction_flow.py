import json
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database import SessionLocal
from app.ml.training import train_baselines
from app.models import MapResult, Match, Round, SourceSnapshot, User


def _ensure_trained_models(client: TestClient) -> None:
    with SessionLocal() as db:
        existing = client.get(
            "/api/v1/models",
            headers={
                "Authorization": "Bearer "
                + client.post(
                    "/api/v1/auth/login",
                    json={"username": "analyst", "password": "Analyst!2026"},
                ).json()["access_token"]
            },
        ).json()
        if existing:
            return
        analyst = db.scalar(select(User).where(User.username == "analyst"))
        snapshot = db.scalar(select(SourceSnapshot).where(SourceSnapshot.status == "verified"))
        train_baselines(
            db,
            snapshot_id=snapshot.id,
            rules_version="BO3-v2.1-alpha",
            actor=analyst,
        )


def test_map_prediction_decision_and_feedback_are_immutable(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    _ensure_trained_models(client)
    with SessionLocal() as db:
        match = db.scalar(select(Match).order_by(Match.scheduled_at).limit(1))
        snapshot = db.get(SourceSnapshot, match.data_snapshot_id)
        target_team = match.team_a_id
        acting_team = match.team_b_id
        map_result = db.scalar(select(MapResult).where(MapResult.map_id == "chalet").limit(1))
        db.add(
            Round(
                map_result_id=map_result.id,
                round_number=999,
                half=2,
                attacking_team_id=target_team,
                defending_team_id=acting_team,
                winner_team_id=target_team,
                outcome="future_leak_negative_fixture",
                score_a_before=6,
                score_b_before=6,
                as_of_time=snapshot.as_of_time + timedelta(days=1),
            )
        )
        db.commit()
        expected_trials = db.scalar(
            select(func.count())
            .select_from(Round)
            .join(MapResult, Round.map_result_id == MapResult.id)
            .where(
                MapResult.map_id == "chalet",
                Round.attacking_team_id == target_team,
                Round.as_of_time <= snapshot.as_of_time,
            )
        )

    prediction_response = client.post(
        "/api/v1/predictions/map",
        headers=analyst_headers,
        json={
            "match_id": str(match.id),
            "data_snapshot_id": str(snapshot.id),
            "acting_team_id": str(acting_team),
            "target_team_id": str(target_team),
            "rules_version": "BO3-v2.1-alpha",
            "map_id": "chalet",
            "side": "attack",
            "prediction_stage": "pre_match",
            "scenario": "baseline",
        },
    )
    assert prediction_response.status_code == 201, prediction_response.text
    prediction = prediction_response.json()
    probability = prediction["probabilities"]
    assert 0 < probability["mean"] < 1
    assert 0 < probability["p_advantage_positive"] < 1
    interval = prediction["intervals"]["mean"]
    assert interval[0] < probability["mean"] < interval[1]
    assert len(prediction["scenarios"]) == 3
    assert prediction["evidence"]["evidence_type"] == "synthetic_test"
    assert prediction["evidence"]["sample_rounds"] == expected_trials

    models = client.get("/api/v1/models", headers=analyst_headers).json()
    candidate = next(model for model in models if model["status"] == "candidate")
    assert candidate["training_snapshot_id"]
    assert candidate["dependency_lock_hash"]
    assert "data" in candidate["model_card_json"]
    assert "owners" in candidate["model_card_json"]
    evaluated = client.post(
        f"/api/v1/models/{candidate['id']}/release",
        headers=analyst_headers,
        json={
            "reason": "Candidate evaluation report reviewed.",
            "evidence": {"evaluation_report_hash": "fixture-eval-hash"},
            "advance_to": "evaluated",
        },
    )
    assert evaluated.status_code == 200, evaluated.text
    blocked_shadow = client.post(
        f"/api/v1/models/{candidate['id']}/release",
        headers=analyst_headers,
        json={
            "reason": "Request shadow with synthetic metrics.",
            "evidence": {"shadow_states": 20},
            "advance_to": "shadow",
        },
    )
    assert blocked_shadow.status_code == 409
    assert blocked_shadow.json()["detail"]["code"] == "formal_release_gate_not_met"

    policies = client.get("/api/v1/models/policies", headers=analyst_headers)
    assert policies.status_code == 200
    assert policies.json()[0]["status"] == "rejected"
    assert policies.json()[0]["support_metrics"]["eligible"] is False
    drift = client.get("/api/v1/models/drift", headers=analyst_headers)
    assert drift.status_code == 200
    assert drift.json()[0]["status"] == "observing"
    rejected_model = client.post(
        f"/api/v1/models/{candidate['id']}/reject",
        headers=analyst_headers,
        json={"reason": "Synthetic candidate does not meet release gate."},
    )
    assert rejected_model.status_code == 200, rejected_model.text
    assert rejected_model.json()["stage"] == "rejected"

    decision_response = client.post(
        f"/api/v1/predictions/{prediction['prediction_id']}/decision",
        headers=analyst_headers,
        json={
            "selected_action": {"action": "manual_counterfactual"},
            "model_action": {"action": "baseline"},
            "reason_code": "R-04",
            "note": "Analyst decision kept separate from the immutable model output.",
            "confidence_at_sign": 0.61,
        },
    )
    assert decision_response.status_code == 201, decision_response.text
    assert decision_response.json()["prediction_id"] == prediction["prediction_id"]

    second_decision = client.post(
        f"/api/v1/predictions/{prediction['prediction_id']}/decision",
        headers=analyst_headers,
        json={
            "selected_action": {"action": "duplicate"},
            "reason_code": "R-99",
        },
    )
    assert second_decision.status_code == 409

    feedback_response = client.post(
        "/api/v1/feedback",
        headers=analyst_headers,
        json={
            "prediction_id": prediction["prediction_id"],
            "actual_sequence": {"map_winner": "team_a"},
            "correction_type": "fact",
            "original_value": {"map_winner": "unknown"},
            "corrected_value": {"map_winner": "team_a"},
            "reason_code": "FACT-CONFIRMED",
            "reason_text": "Synthetic post-match fixture confirmed against a VOD annotation.",
            "evidence": {"vod_timestamp": 118, "fixture": True},
        },
    )
    assert feedback_response.status_code == 201, feedback_response.text
    feedback = feedback_response.json()
    review = client.post(
        f"/api/v1/feedback/{feedback['id']}/review",
        headers=analyst_headers,
        json={"decision": "accepted", "note": "Fixture evidence reviewed."},
    )
    assert review.status_code == 200
    assert review.json()["review_status"] == "accepted"
    diff_response = client.get(
        f"/api/v1/feedback/diff/{prediction['prediction_id']}",
        headers=analyst_headers,
    )
    assert diff_response.status_code == 200, diff_response.text
    assert diff_response.json()["prediction"]["immutable"] is True
    assert diff_response.json()["differences"][0]["changed_fields"]

    jobs = client.get("/api/v1/ingest/jobs?limit=20", headers=analyst_headers)
    assert jobs.status_code == 200
    assert jobs.json()
    job_id = jobs.json()[0]["id"]
    job = client.get(f"/api/v1/ingest/jobs/{job_id}", headers=analyst_headers)
    assert job.status_code == 200
    assert job.json()["status"] in {"succeeded", "partial", "failed", "dead_letter"}
    with client.stream(
        "GET",
        f"/api/v1/ingest/jobs/{job_id}/events",
        headers=analyst_headers,
    ) as stream:
        assert stream.status_code == 200
        data_line = next(line for line in stream.iter_lines() if line.startswith("data:"))
    event = json.loads(data_line.removeprefix("data:").strip())
    assert event["job_id"] == job_id
    assert event["status"] in {"succeeded", "partial", "failed", "dead_letter"}


def test_series_simulation_rejects_non_complementary_probabilities(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    invalid = client.post(
        "/api/v1/predictions/simulate",
        headers=analyst_headers,
        json={
            "team_a_map_probability": 0.8,
            "team_b_map_probability": 0.8,
            "best_of": 3,
            "simulations": 500,
            "seed": 7,
        },
    )
    assert invalid.status_code == 422
    valid = client.post(
        "/api/v1/predictions/simulate",
        headers=analyst_headers,
        json={
            "team_a_map_probability": 0.56,
            "team_b_map_probability": 0.44,
            "best_of": 3,
            "simulations": 500,
            "seed": 7,
        },
    )
    assert valid.status_code == 200
    result = valid.json()
    assert 0 <= result["p10"] <= result["mean"] <= result["upper_90"] <= 1

    with SessionLocal() as db:
        match = db.scalar(select(Match).order_by(Match.scheduled_at).limit(1))
    decision = client.post(
        "/api/v1/predictions/series-decision",
        headers=analyst_headers,
        json={
            "match_id": str(match.id),
            "data_snapshot_id": str(match.data_snapshot_id),
            "acting_team_id": str(match.team_a_id),
            "target_team_id": str(match.team_a_id),
            "rules_version": match.rules_version,
            "prediction_stage": "pre_match",
            "best_of": 3,
            "simulations": 500,
            "seed": 7,
            "actions": [
                {
                    "action_id": "pick-nighthaven",
                    "label": "Pick Nighthaven",
                    "map_id": "nighthaven_labs",
                    "side": "attack",
                },
                {
                    "action_id": "pick-lair",
                    "label": "Pick Lair",
                    "map_id": "lair",
                    "side": "defense",
                },
            ],
        },
    )
    assert decision.status_code == 201, decision.text
    actions = decision.json()["probabilities"]["top_actions"]
    assert len(actions) == 2
    assert actions[0]["max_regret"] == 0


def test_prediction_context_binding_and_tactic_stage_isolation(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    _ensure_trained_models(client)
    with SessionLocal() as db:
        match = db.scalar(select(Match).order_by(Match.scheduled_at).limit(1))
        source = db.get(SourceSnapshot, match.data_snapshot_id)
        assert source is not None
        unrelated_snapshot = SourceSnapshot(
            source_type="manual",
            source_url=None,
            retrieved_at=source.retrieved_at,
            source_revision="unrelated-snapshot",
            content_hash="unrelated-" + source.content_hash,
            parser_version="test",
            as_of_time=source.as_of_time,
            payload_json={},
            status="verified",
            license_status="test",
            immutable=True,
        )
        db.add(unrelated_snapshot)
        db.commit()
        db.refresh(unrelated_snapshot)

    base_payload = {
        "match_id": str(match.id),
        "acting_team_id": str(match.team_b_id),
        "target_team_id": str(match.team_a_id),
        "rules_version": match.rules_version,
        "map_id": "chalet",
        "side": "attack",
        "prediction_stage": "pre_match",
    }
    mismatch = client.post(
        "/api/v1/predictions/map",
        headers=analyst_headers,
        json={**base_payload, "data_snapshot_id": str(unrelated_snapshot.id)},
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["detail"]["code"] == "data_snapshot_not_bound_to_match"

    rules_mismatch = client.post(
        "/api/v1/predictions/map",
        headers=analyst_headers,
        json={
            **base_payload,
            "data_snapshot_id": str(source.id),
            "rules_version": "BO5-v2.1-alpha",
        },
    )
    assert rules_mismatch.status_code == 409
    assert rules_mismatch.json()["detail"]["code"] == "rules_version_mismatch"

    stage_leak = client.post(
        "/api/v1/predictions/tactics",
        headers=analyst_headers,
        json={
            "match_id": str(match.id),
            "data_snapshot_id": str(source.id),
            "team_id": str(match.team_a_id),
            "rules_version": match.rules_version,
            "map_id": "chalet",
            "lineup": ["Lion", "Dokkaebi", "Sens", "Ace", "Hibana"],
            "tags": ["2F"],
            "prediction_stage": "pre_match",
        },
    )
    assert stage_leak.status_code == 409
    assert stage_leak.json()["detail"]["code"] == "pre_match_must_not_include_current_lineup"

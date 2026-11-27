from concurrent.futures import ThreadPoolExecutor
from random import Random
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.database import get_db
from app.domain.bp_rules import apply_action, legal_actions, start_state
from app.main import app

PUBLIC_OPERATIONS = {
    ("GET", "/"),
    ("GET", "/healthz"),
    ("GET", "/readyz"),
    ("GET", "/metrics"),
    ("GET", "/metrics/prometheus"),
    ("GET", "/api/v1/capabilities"),
    ("POST", "/api/v1/auth/token"),
    ("POST", "/api/v1/auth/login"),
}

GUEST_POST_ALLOWLIST = {
    "/api/v1/auth/token",
    "/api/v1/auth/login",
    "/api/v1/rules/{version}/tree",
}


def _concrete_path(path: str) -> str:
    replacements = {
        "model_type": "map_probability",
        "version": "BO3-v2.1-alpha",
    }
    for name in (
        "competition_id",
        "feedback_id",
        "match_id",
        "model_run_id",
        "prediction_id",
        "review_id",
        "snapshot_id",
        "tactic_id",
        "team_id",
        "user_id",
    ):
        replacements[name] = str(UUID(int=0))
    for name, value in replacements.items():
        path = path.replace(f"{{{name}}}", value)
    return path


def _write_routes() -> list[tuple[str, str]]:
    routes: list[tuple[str, str]] = []
    for path, path_item in app.openapi()["paths"].items():
        if not path.startswith("/api/v1"):
            continue
        for method in sorted(set(path_item) & {"post", "put", "patch", "delete"}):
            routes.append((method, path))
    return sorted({(method.upper(), path) for method, path in routes})


def test_openapi_contract_inventory_and_security_scheme(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    assert len(paths) >= 67
    assert {
        "/api/v1/imports/matches/file",
        "/api/v1/imports/rounds/file",
        "/api/v1/teams/{team_id}/model-scope",
        "/api/v1/predictions/simulate",
    } <= set(paths)

    operation_ids: list[str] = []
    for path, path_item in paths.items():
        for method, operation in path_item.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            operation_ids.append(operation["operationId"])
            assert operation["responses"]
            if (method.upper(), path) not in PUBLIC_OPERATIONS:
                assert operation.get("security"), f"{method.upper()} {path} lacks auth contract"
    assert len(operation_ids) == len(set(operation_ids))

    checks = {
        "/api/v1/competitions": {"id", "slug", "name", "status"},
        "/api/v1/teams": {"id", "name", "short_name", "region"},
        "/api/v1/matches": {
            "id",
            "competition_id",
            "team_a_id",
            "team_b_id",
            "data_snapshot_id",
        },
        "/api/v1/snapshots": {"id", "source_type", "as_of_time", "status"},
    }
    for path, required_fields in checks.items():
        response = client.get(path, headers=analyst_headers)
        assert response.status_code == 200, response.text
        rows = response.json()
        assert isinstance(rows, list) and rows
        assert required_fields <= set(rows[0])
    assert client.get("/api/v1/models", headers=analyst_headers).status_code == 200
    model_properties = schema["components"]["schemas"]["ModelRunRead"]["properties"]
    assert {"id", "model_type", "version", "status", "model_card_json"} <= set(model_properties)


def test_every_state_changing_route_blocks_guest_writes(
    client: TestClient,
    guest_headers: dict[str, str],
) -> None:
    routes = [
        (method, path) for method, path in _write_routes() if path not in GUEST_POST_ALLOWLIST
    ]
    assert len(routes) >= 30
    failures: list[str] = []
    for method, path in routes:
        response = client.request(
            method,
            _concrete_path(path),
            headers=guest_headers,
            json={},
        )
        body = response.json()
        if (
            response.status_code != 403
            or body.get("detail", {}).get("code") != "guest_write_forbidden"
        ):
            failures.append(f"{method} {path}: {response.status_code} {body}")
    assert failures == []


def test_public_guest_rule_tree_remains_read_only(
    client: TestClient,
    guest_headers: dict[str, str],
) -> None:
    match = client.get("/api/v1/matches", headers=guest_headers).json()[0]
    response = client.post(
        "/api/v1/rules/BO3-v2.1-alpha/tree",
        headers=guest_headers,
        json={
            "team_a_id": match["team_a_id"],
            "team_b_id": match["team_b_id"],
            "map_pool": ["a", "b", "c", "d", "e", "f", "g"],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["leaf_count"] == 20_160


@pytest.mark.parametrize(
    ("rules_version", "selected_count"),
    [
        ("BO1-v2.1-alpha", 1),
        ("BO3-v2.1-alpha", 3),
        ("BO5-v2.1-alpha", 5),
    ],
)
def test_generated_bp_paths_preserve_state_invariants(
    rules_version: str,
    selected_count: int,
) -> None:
    map_pool = ["a", "b", "c", "d", "e", "f", "g"]
    for seed in range(24):
        rng = Random(seed)
        state = start_state(
            match_id=uuid4(),
            team_a_id=uuid4(),
            team_b_id=uuid4(),
            map_pool=map_pool,
            rules_version=rules_version,
        )
        while not state.completed:
            original_hash = state.state_hash
            assert state.state_hash == original_hash
            actions = legal_actions(state)
            assert actions
            for action in actions:
                if action["action_type"] in {"BAN_MAP", "PICK_MAP", "AUTO_DECIDER"}:
                    assert action["target"] in state.remaining_maps
                elif action["action_type"] == "SELECT_SIDE":
                    assert action["target"] in state.selected_maps
            action = actions[rng.randrange(len(actions))]
            next_state = apply_action(state, action)
            assert next_state.sequence_index == state.sequence_index + 1
            assert next_state.history[-1]["action_id"] == action["action_id"]
            banned = {
                item["target"] for item in next_state.history if item["action_type"] == "BAN_MAP"
            }
            accounted = set(next_state.remaining_maps + next_state.selected_maps + list(banned))
            assert accounted == set(map_pool)
            assert not set(next_state.remaining_maps) & set(next_state.selected_maps)
            assert len(accounted) == len(map_pool)
            assert next_state.state_hash == next_state.state_hash
            state = next_state
        assert state.remaining_maps == []
        assert len(state.selected_maps) == selected_count
        assert len(set(state.selected_maps)) == selected_count
        assert state.actor is None


def test_concurrent_review_decisions_have_exactly_one_winner(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    team = client.get("/api/v1/teams", headers=analyst_headers).json()[0]
    created = client.post(
        "/api/v1/reviews",
        headers=analyst_headers,
        json={
            "target_table": "teams",
            "target_id": team["id"],
            "field_name": "default_style_epoch",
            "original_value": team["default_style_epoch"],
            "proposed_value": f"concurrent-{uuid4().hex[:10]}",
            "reason_code": "B16-CONCURRENCY",
            "reason_text": "Concurrent optimistic-lock validation.",
        },
    )
    assert created.status_code == 201, created.text
    review_id = created.json()["id"]
    barrier = Barrier(2)

    def decide() -> int:
        barrier.wait(timeout=5)
        response = client.post(
            f"/api/v1/reviews/{review_id}/decision",
            headers=analyst_headers,
            json={
                "decision": "verified",
                "reason": "Concurrent decision attempt.",
                "expected_version": 1,
            },
        )
        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = sorted(executor.map(lambda _: decide(), range(2)))
    assert statuses == [200, 409], statuses


def test_concurrent_review_creation_has_one_active_override(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    team = client.get("/api/v1/teams", headers=analyst_headers).json()[-1]
    payload = {
        "target_table": "teams",
        "target_id": team["id"],
        "field_name": "name",
        "original_value": team["name"],
        "proposed_value": f"Concurrent Team {uuid4().hex[:8]}",
        "reason_code": "B16-CONCURRENCY",
        "reason_text": "Concurrent pending override uniqueness validation.",
    }
    barrier = Barrier(2)

    def create() -> int:
        barrier.wait(timeout=5)
        response = client.post(
            "/api/v1/reviews",
            headers=analyst_headers,
            json=payload,
        )
        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = sorted(executor.map(lambda _: create(), range(2)))
    assert statuses == [201, 409], statuses


def test_concurrent_review_revoke_has_exactly_one_winner(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    team = client.get("/api/v1/teams", headers=analyst_headers).json()[1]
    original = team["default_style_epoch"]
    created = client.post(
        "/api/v1/reviews",
        headers=analyst_headers,
        json={
            "target_table": "teams",
            "target_id": team["id"],
            "field_name": "default_style_epoch",
            "original_value": original,
            "proposed_value": f"revoke-concurrent-{uuid4().hex[:8]}",
            "reason_code": "B16-CONCURRENCY",
            "reason_text": "Concurrent revoke validation.",
        },
    )
    assert created.status_code == 201, created.text
    review_id = created.json()["id"]
    decided = client.post(
        f"/api/v1/reviews/{review_id}/decision",
        headers=analyst_headers,
        json={
            "decision": "verified",
            "reason": "Set up verified row for concurrent revoke.",
            "expected_version": 1,
        },
    )
    assert decided.status_code == 200, decided.text
    barrier = Barrier(2)

    def revoke() -> int:
        barrier.wait(timeout=5)
        response = client.post(
            f"/api/v1/reviews/{review_id}/revoke",
            headers=analyst_headers,
            json={
                "reason": "Concurrent revoke attempt.",
                "expected_version": 2,
            },
        )
        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = sorted(executor.map(lambda _: revoke(), range(2)))
    assert statuses == [200, 409], statuses


def test_fault_injection_and_request_id_contract(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    invalid_token = client.get(
        "/api/v1/teams",
        headers={"Authorization": "Bearer forged-token"},
    )
    assert invalid_token.status_code == 401
    assert invalid_token.json()["detail"]["code"] == "invalid_token"
    assert invalid_token.headers["X-Request-ID"]

    malformed = client.get("/api/v1/predictions/not-a-uuid", headers=analyst_headers)
    assert malformed.status_code == 422
    assert "Traceback" not in malformed.text

    oversized = client.post(
        "/api/v1/imports/competition-teams/file",
        headers=analyst_headers,
        data={
            "competition_id": "00000000-0000-0000-0000-000000000000",
            "commit": "false",
        },
        files={"file": ("oversized.csv", b"x" * (5 * 1024 * 1024 + 1), "text/csv")},
    )
    assert oversized.status_code == 413
    assert oversized.json()["detail"]["code"] == "file_exceeds_5mb"

    def broken_db():
        raise OperationalError("SELECT 1", {}, Exception("injected database outage"))

    app.dependency_overrides[get_db] = broken_db
    try:
        unavailable = client.get("/readyz")
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert unavailable.status_code == 503
    assert unavailable.json()["error"]["code"] == "database_unavailable"
    assert unavailable.headers["X-Request-ID"]


def test_pre_match_rejects_final_lineup_leak(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    match = client.get("/api/v1/matches", headers=analyst_headers).json()[0]
    response = client.post(
        "/api/v1/predictions/tactics",
        headers=analyst_headers,
        json={
            "match_id": match["id"],
            "data_snapshot_id": match["data_snapshot_id"],
            "team_id": match["team_a_id"],
            "rules_version": match["rules_version"],
            "map_id": "chalet",
            "lineup": ["Lion", "Dokkaebi", "Sens", "Ace", "Hibana"],
            "tags": ["2F"],
            "prediction_stage": "pre_match",
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "pre_match_must_not_include_current_lineup"

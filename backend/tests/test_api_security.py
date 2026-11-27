import csv
from datetime import UTC, date, datetime, timedelta
from io import BytesIO, StringIO
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import SessionLocal, engine
from app.domain.bp_rules import BPState, apply_action, legal_actions
from app.models import (
    CORE_TABLE_NAMES,
    Base,
    ModelRelease,
    ModelRun,
    TacticLabel,
    TacticRecord,
    User,
    VetoAction,
    VetoState,
)
from app.security import hash_password
from app.services.model_registry import rollback_model


def test_database_contains_29_core_tables(client: TestClient) -> None:
    tables = set(inspect(engine).get_table_names())
    assert CORE_TABLE_NAMES <= tables
    assert len(CORE_TABLE_NAMES) == 29
    assert {"users", "audit_events"} <= tables
    forbidden_team_columns = {"is_ally", "is_opponent", "ally_team", "enemy_team"}
    for table_name in ("teams", "competition_teams"):
        assert forbidden_team_columns.isdisjoint(Base.metadata.tables[table_name].columns.keys())
    assert Base.metadata.tables["competitions"].columns["slug"].unique
    assert Base.metadata.tables["predictions"].columns["payload_hash"].unique
    assert Base.metadata.tables["decisions"].columns["prediction_id"].unique
    assert "ck_users_users_role_allowed" in {
        constraint.name for constraint in Base.metadata.tables["users"].constraints
    }
    assert "ck_matches_match_teams_distinct" in {
        constraint.name for constraint in Base.metadata.tables["matches"].constraints
    }


def test_database_allows_admin_but_rejects_unknown_role(client: TestClient) -> None:
    _ = client
    with SessionLocal() as db:
        assert db.scalar(select(User).where(User.username == "root")).role == "admin"
        db.add(
            User(
                username="hidden-superuser",
                display_name="Hidden Superuser",
                role="superuser",
                password_hash=hash_password("NotAllowed!123"),
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_health_and_manual_only_capabilities(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    assert client.get("/healthz").json()["status"] == "ok"
    assert client.get("/readyz").json()["users"] >= 4
    capabilities = client.get("/api/v1/capabilities").json()
    assert capabilities["roles"] == ["admin", "analyst", "guest"]
    assert capabilities["liquipedia_api"] is False
    assert capabilities["liquipedia_mode"] == "manual_only"
    assert client.get("/api/v1/me", headers=analyst_headers).json()["role"] == "analyst"


def test_guest_can_read_but_write_is_forbidden_and_audited(
    client: TestClient,
    guest_headers: dict[str, str],
    analyst_headers: dict[str, str],
) -> None:
    response = client.get("/api/v1/competitions", headers=guest_headers)
    assert response.status_code == 200
    forbidden = client.post(
        "/api/v1/competitions",
        headers=guest_headers,
        json={"slug": "guest-write", "name": "Guest write"},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["detail"]["code"] == "guest_write_forbidden"
    audit = client.get("/api/v1/audit?limit=20", headers=analyst_headers).json()
    assert any(
        event["actor_role"] == "guest" and event["reason"] == "guest_write_forbidden"
        for event in audit
    )


def test_manual_team_import_preview_then_commit(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    competition = client.get("/api/v1/competitions", headers=analyst_headers).json()[0]
    payload = {
        "competition_id": competition["id"],
        "commit": False,
        "source_name": "analyst-manual-entry",
        "rows": [
            {
                "team_name": "Test Wolves Academy",
                "team_short_name": "TWA",
                "region": "Test Region",
                "aliases": ["TW Academy"],
                "confirmed": True,
            }
        ],
    }
    preview = client.post(
        "/api/v1/imports/competition-teams",
        headers=analyst_headers,
        json=payload,
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["status"] == "succeeded"
    assert preview.json()["snapshot_id"] is None
    assert preview.json()["new_count"] == 1
    assert preview.json()["conflict_count"] == 0

    payload["commit"] = True
    payload["idempotency_key"] = "manual-import-test-commit-v1"
    committed = client.post(
        "/api/v1/imports/competition-teams",
        headers=analyst_headers,
        json=payload,
    )
    assert committed.status_code == 200, committed.text
    body = committed.json()
    assert body["status"] == "succeeded"
    assert body["success_count"] == 1
    assert body["snapshot_id"] is not None

    replay = client.post(
        "/api/v1/imports/competition-teams",
        headers=analyst_headers,
        json=payload,
    )
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True


def test_csv_import_preview(client: TestClient, analyst_headers: dict[str, str]) -> None:
    competition = client.get("/api/v1/competitions", headers=analyst_headers).json()[0]
    csv_body = (
        "\ufeffteam_name,team_short_name,region,aliases,confirmed\n"
        "CSV Academy,CSVA,APAC,CSV A|CSV-B,true\n"
    )
    response = client.post(
        "/api/v1/imports/competition-teams/file",
        headers=analyst_headers,
        data={"competition_id": competition["id"], "commit": "false"},
        files={"file": ("teams.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["manual_only"] is True
    assert response.json()["success_count"] == 1

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["team_name", "team_short_name", "region", "aliases", "confirmed"])
    sheet.append(["XLSX Academy", "XLA", "Europe", "XLSX A;XLSX-B", True])
    buffer = BytesIO()
    workbook.save(buffer)
    xlsx_response = client.post(
        "/api/v1/imports/competition-teams/file",
        headers=analyst_headers,
        data={"competition_id": competition["id"], "commit": "false"},
        files={
            "file": (
                "teams.xlsx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert xlsx_response.status_code == 200, xlsx_response.text
    assert xlsx_response.json()["success_count"] == 1


def test_match_and_round_csv_import(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    competition = client.get("/api/v1/competitions", headers=analyst_headers).json()[0]
    teams = client.get("/api/v1/teams", headers=analyst_headers).json()[:2]
    relations = client.get(
        f"/api/v1/competitions/{competition['id']}/teams",
        headers=analyst_headers,
    ).json()
    related_ids = {relation["team_id"] for relation in relations}
    selected = [team for team in teams if team["id"] in related_ids]
    assert len(selected) >= 2
    map_pool = client.get("/api/v1/map-pools", headers=analyst_headers).json()[0]
    snapshot = client.get("/api/v1/snapshots", headers=analyst_headers).json()[-1]
    match_csv = (
        "team_a_short_name,team_b_short_name,scheduled_at,best_of,rules_version,"
        "map_pool_version,data_snapshot_id,stage\n"
        f"{selected[0]['short_name']},{selected[1]['short_name']},"
        f"2027-01-01T10:00:00+00:00,3,BO3-v2.1-alpha,{map_pool['version']},"
        f"{snapshot['id']},import-test\n"
    ).encode()
    preview = client.post(
        "/api/v1/imports/matches/file",
        headers=analyst_headers,
        data={"competition_id": competition["id"], "commit": "false"},
        files={"file": ("matches.csv", match_csv, "text/csv")},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["success_count"] == 1
    committed = client.post(
        "/api/v1/imports/matches/file",
        headers=analyst_headers,
        data={"competition_id": competition["id"], "commit": "true"},
        files={"file": ("matches.csv", match_csv, "text/csv")},
    )
    assert committed.status_code == 200, committed.text
    imported_match_id = committed.json()["rows"][0]["match_id"]

    round_csv = (
        "match_id,map_id,map_order,map_winner_team_short_name,team_a_rounds,"
        "team_b_rounds,round_number,half,attacker_team_short_name,"
        "defender_team_short_name,winner_team_short_name,outcome,"
        "score_a_before,score_b_before,as_of_time\n"
        f"{imported_match_id},chalet,1,{selected[0]['short_name']},7,5,1,1,"
        f"{selected[0]['short_name']},{selected[1]['short_name']},"
        f"{selected[0]['short_name']},imported_round,0,0,2026-11-22T09:00:00+00:00\n"
    ).encode()
    round_committed = client.post(
        "/api/v1/imports/rounds/file",
        headers=analyst_headers,
        data={"commit": "true"},
        files={"file": ("rounds.csv", round_csv, "text/csv")},
    )
    assert round_committed.status_code == 200, round_committed.text
    assert round_committed.json()["success_count"] == 1, round_committed.json()["rows"]


def test_guest_management_and_deactivation(
    client: TestClient,
    analyst_headers: dict[str, str],
    guest_headers: dict[str, str],
) -> None:
    guest_users = client.get("/api/v1/users", headers=guest_headers)
    assert guest_users.status_code == 200
    assert [user["role"] for user in guest_users.json()] == ["guest"]
    invited = client.post(
        "/api/v1/users/invite",
        headers=analyst_headers,
        json={
            "username": "review_guest",
            "email": "review-guest@mapbp.local",
            "display_name": "Review Guest",
            "temporary_password": "ReviewGuest!2026",
        },
    )
    assert invited.status_code == 201, invited.text
    assert invited.json()["role"] == "guest"
    deactivated = client.post(
        f"/api/v1/users/{invited.json()['id']}/deactivate",
        headers=analyst_headers,
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    login_after_deactivate = client.post(
        "/api/v1/auth/login",
        json={"username": "review_guest", "password": "ReviewGuest!2026"},
    )
    assert login_after_deactivate.status_code == 401


def test_root_first_use_login_and_admin_manages_analysts(
    client: TestClient,
    root_headers: dict[str, str],
    analyst_headers: dict[str, str],
) -> None:
    root_me = client.get("/api/v1/auth/me", headers=root_headers)
    assert root_me.status_code == 200
    assert root_me.json()["username"] == "root"
    assert root_me.json()["role"] == "admin"
    assert root_me.json()["password_setup_required"] is False

    wrong_root_login = client.post(
        "/api/v1/auth/login",
        json={"username": "root", "password": "wrong-after-first-bind"},
    )
    assert wrong_root_login.status_code == 401

    suffix = uuid4().hex[:8]
    analyst_name = f"managed_analyst_{suffix}"
    created = client.post(
        "/api/v1/users/analysts",
        headers=root_headers,
        json={
            "username": analyst_name,
            "email": f"{analyst_name}@mapbp.local",
            "display_name": "Managed Analyst",
            "temporary_password": "ManagedAnalyst!2026",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "analyst"

    forbidden_create = client.post(
        "/api/v1/users/analysts",
        headers=analyst_headers,
        json={
            "username": f"forbidden_{suffix}",
            "email": f"forbidden_{suffix}@mapbp.local",
            "display_name": "Forbidden Analyst",
            "temporary_password": "ForbiddenAnalyst!2026",
        },
    )
    assert forbidden_create.status_code == 403

    deactivated = client.post(
        f"/api/v1/users/{created.json()['id']}/deactivate",
        headers=root_headers,
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    inactive_login = client.post(
        "/api/v1/auth/login",
        json={"username": analyst_name, "password": "ManagedAnalyst!2026"},
    )
    assert inactive_login.status_code == 401

    reactivated = client.post(
        f"/api/v1/users/{created.json()['id']}/reactivate",
        headers=root_headers,
    )
    assert reactivated.status_code == 200
    active_login = client.post(
        "/api/v1/auth/login",
        json={"username": analyst_name, "password": "ManagedAnalyst!2026"},
    )
    assert active_login.status_code == 200

    revoked = client.post(
        f"/api/v1/users/{created.json()['id']}/revoke",
        headers=root_headers,
        json={"reason": "UAT account lifecycle complete"},
    )
    assert revoked.status_code == 200
    assert revoked.json()["revoked_at"] is not None
    revoked_login = client.post(
        "/api/v1/auth/login",
        json={"username": analyst_name, "password": "ManagedAnalyst!2026"},
    )
    assert revoked_login.status_code == 401

    root_revoke = client.post(
        f"/api/v1/users/{root_me.json()['id']}/revoke",
        headers=root_headers,
        json={"reason": "must remain protected"},
    )
    assert root_revoke.status_code == 409

    admin_business_write = client.post(
        "/api/v1/teams",
        headers=root_headers,
        json={
            "name": f"Root Managed Team {suffix}",
            "short_name": f"RM{suffix[:4]}",
            "region": "International",
            "aliases": [],
        },
    )
    assert admin_business_write.status_code == 201


def test_manual_override_review_supports_optimistic_concurrency(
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
            "proposed_value": f"epoch-{uuid4().hex[:8]}",
            "reason_code": "FIELD-DIFF",
            "reason_text": "Synthetic review fixture for concurrency validation.",
        },
    )
    assert created.status_code == 201, created.text
    review = created.json()
    accepted = client.post(
        f"/api/v1/reviews/{review['id']}/decision",
        headers=analyst_headers,
        json={
            "decision": "verified",
            "reason": "Evidence checked.",
            "expected_version": 1,
        },
    )
    assert accepted.status_code == 200
    assert accepted.json()["row_version"] == 2
    updated_team = client.get("/api/v1/teams", headers=analyst_headers).json()
    assert (
        next(item for item in updated_team if item["id"] == team["id"])["default_style_epoch"]
        == review["proposed_value"]
    )
    repeated = client.post(
        f"/api/v1/reviews/{review['id']}/decision",
        headers=analyst_headers,
        json={
            "decision": "rejected",
            "reason": "Attempted second decision.",
            "expected_version": 2,
        },
    )
    assert repeated.status_code == 409
    revoked = client.post(
        f"/api/v1/reviews/{review['id']}/revoke",
        headers=analyst_headers,
        json={
            "reason": "Restore prior confirmed value.",
            "expected_version": 2,
        },
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "superseded"
    restored_team = client.get("/api/v1/teams", headers=analyst_headers).json()
    assert (
        next(item for item in restored_team if item["id"] == team["id"])["default_style_epoch"]
        == team["default_style_epoch"]
    )


def test_team_profile_and_rule_apis(
    client: TestClient,
    guest_headers: dict[str, str],
    analyst_headers: dict[str, str],
) -> None:
    team = client.get("/api/v1/teams", headers=guest_headers).json()[0]
    profile = client.get(f"/api/v1/teams/{team['id']}/profile", headers=guest_headers)
    assert profile.status_code == 200
    assert profile.json()["team"]["id"] == team["id"]
    assert profile.json()["tactic_record_count"] > 0
    rules = client.get("/api/v1/rules", headers=guest_headers)
    assert rules.status_code == 200
    assert {item["best_of"] for item in rules.json()} == {1, 3, 5}
    match = client.get("/api/v1/matches", headers=guest_headers).json()[0]
    tree = client.post(
        "/api/v1/rules/BO5-v2.1-alpha/tree",
        headers=guest_headers,
        json={
            "team_a_id": match["team_a_id"],
            "team_b_id": match["team_b_id"],
            "map_pool": ["a", "b", "c", "d", "e", "f", "g"],
        },
    )
    assert tree.status_code == 200, tree.text
    assert tree.json()["leaf_count"] == 80_640
    updated = client.patch(
        f"/api/v1/teams/{team['id']}",
        headers=analyst_headers,
        json={"default_style_epoch": "test-epoch-2"},
    )
    assert updated.status_code == 200, updated.text
    roster = client.post(
        f"/api/v1/teams/{team['id']}/rosters",
        headers=analyst_headers,
        json={
            "player_handle": "audit-player",
            "valid_from": date.today().isoformat(),
        },
    )
    assert roster.status_code == 201, roster.text
    competition = client.get("/api/v1/competitions", headers=analyst_headers).json()[0]
    competition_teams = client.get(
        f"/api/v1/competitions/{competition['id']}/teams",
        headers=analyst_headers,
    ).json()
    map_pool = client.get("/api/v1/map-pools", headers=analyst_headers).json()[0]
    match = client.get("/api/v1/matches", headers=analyst_headers).json()[0]
    ad_hoc = client.post(
        "/api/v1/matches",
        headers=analyst_headers,
        json={
            "competition_id": competition["id"],
            "team_a_id": competition_teams[0]["team_id"],
            "team_b_id": competition_teams[1]["team_id"],
            "scheduled_at": datetime.now(UTC).isoformat(),
            "best_of": 3,
            "rules_version": "BO3-v2.1-alpha",
            "map_pool_version_id": map_pool["id"],
            "data_snapshot_id": match["data_snapshot_id"],
            "stage": "ad_hoc_test",
        },
    )
    assert ad_hoc.status_code == 201, ad_hoc.text
    quality = client.get(
        f"/api/v1/data-quality/{match['data_snapshot_id']}",
        headers=analyst_headers,
    )
    assert quality.status_code == 200, quality.text
    assert "bp_completeness" in quality.json()
    assert quality.json()["publish_gate_passed"] is False
    models = client.get("/api/v1/models", headers=analyst_headers).json()
    if not models:
        trained = client.post(
            "/api/v1/models/train-baselines",
            headers=analyst_headers,
            json={
                "snapshot_id": match["data_snapshot_id"],
                "rules_version": "BO3-v2.1-alpha",
            },
        )
        assert trained.status_code == 200, trained.text
        models = client.get("/api/v1/models", headers=analyst_headers).json()
    source_model = models[0]
    scoped_model = client.post(
        f"/api/v1/teams/{team['id']}/model-scope",
        headers=analyst_headers,
        json={
            "source_model_run_id": source_model["id"],
            "style_epoch": "team-scope-test",
            "reason": "Create isolated team scope candidate.",
        },
    )
    assert scoped_model.status_code == 200, scoped_model.text
    updated_profile = client.get(
        f"/api/v1/teams/{team['id']}/profile",
        headers=analyst_headers,
    ).json()
    assert updated_profile["model_scope"] == "team"
    assert any(model["id"] == scoped_model.json()["id"] for model in updated_profile["models"])


def test_team_current_roster_replaces_five_players_and_staff_without_changing_tactics(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    team = client.get("/api/v1/teams", headers=analyst_headers).json()[0]
    with SessionLocal() as db:
        tactic_rows_before = [
            (
                str(row.id),
                list(row.lineup),
                list(row.player_lineup) if row.player_lineup else None,
            )
            for row in db.scalars(
                select(TacticRecord).where(TacticRecord.team_id == UUID(team["id"]))
            ).all()
        ]

    replacement = client.put(
        f"/api/v1/teams/{team['id']}/rosters/current",
        headers=analyst_headers,
        json={
            "players": [
                "RosterOne",
                "RosterTwo",
                "RosterThree",
                "RosterFour",
                "RosterFive",
            ],
            "staff": [
                {"display_name": "Head Coach", "role": "coach"},
                {"display_name": "Analyst One", "role": "analyst"},
                {"display_name": "Analyst Two", "role": "analyst"},
            ],
        },
    )
    assert replacement.status_code == 200, replacement.text
    profile = client.get(
        f"/api/v1/teams/{team['id']}/profile",
        headers=analyst_headers,
    ).json()
    assert {row["player_handle"] for row in profile["active_roster"]} == {
        "RosterOne",
        "RosterTwo",
        "RosterThree",
        "RosterFour",
        "RosterFive",
    }
    assert profile["staff"] == [
        {
            "display_name": "Head Coach",
            "role": "coach",
            "valid_from": profile["staff"][0]["valid_from"],
            "valid_to": None,
        },
        {
            "display_name": "Analyst One",
            "role": "analyst",
            "valid_from": profile["staff"][1]["valid_from"],
            "valid_to": None,
        },
        {
            "display_name": "Analyst Two",
            "role": "analyst",
            "valid_from": profile["staff"][2]["valid_from"],
            "valid_to": None,
        },
    ]
    with SessionLocal() as db:
        tactic_rows_after = [
            (
                str(row.id),
                list(row.lineup),
                list(row.player_lineup) if row.player_lineup else None,
            )
            for row in db.scalars(
                select(TacticRecord).where(TacticRecord.team_id == UUID(team["id"]))
            ).all()
        ]
    assert tactic_rows_after == tactic_rows_before

    invalid = client.put(
        f"/api/v1/teams/{team['id']}/rosters/current",
        headers=analyst_headers,
        json={
            "players": ["OnlyOne", "OnlyTwo", "OnlyThree", "OnlyFour"],
            "staff": [],
        },
    )
    assert invalid.status_code == 422

    duplicate_players = client.put(
        f"/api/v1/teams/{team['id']}/rosters/current",
        headers=analyst_headers,
        json={
            "players": ["Same", "same", "Three", "Four", "Five"],
            "staff": [],
        },
    )
    assert duplicate_players.status_code == 422

    duplicate_coaches = client.put(
        f"/api/v1/teams/{team['id']}/rosters/current",
        headers=analyst_headers,
        json={
            "players": ["One", "Two", "Three", "Four", "Five"],
            "staff": [
                {"display_name": "Coach A", "role": "coach"},
                {"display_name": "Coach B", "role": "coach"},
            ],
        },
    )
    assert duplicate_coaches.status_code == 422


def test_competition_bootstrap_manual_roster_and_match_creation(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    suffix = uuid4().hex[:8]
    teams = []
    for code in ("ALPHA", "BRAVO"):
        team_response = client.post(
            "/api/v1/teams",
            headers=analyst_headers,
            json={
                "name": f"Competition Test {code} {suffix}",
                "short_name": f"{code[:2]}{suffix[:4]}",
                "region": "International",
                "aliases": [code],
            },
        )
        assert team_response.status_code == 201, team_response.text
        teams.append(team_response.json())

    event_map_pool = [
        "bank",
        "border",
        "chalet",
        "clubhouse",
        "fortress",
        "kafe-dostoyevsky",
        "lair",
        "nighthaven-labs",
        "villa",
    ]
    competition_response = client.post(
        "/api/v1/competitions",
        headers=analyst_headers,
        json={
            "slug": f"event-admin-{suffix}",
            "name": f"Event Admin {suffix}",
            "stage": "Group Stage",
            "region": "International",
            "starts_at": datetime.now(UTC).isoformat(),
            "map_pool": event_map_pool,
            "map_pool_version": f"event-pool-{suffix}",
        },
    )
    assert competition_response.status_code == 201, competition_response.text
    competition = competition_response.json()

    pools = client.get(
        f"/api/v1/map-pools?competition_id={competition['id']}",
        headers=analyst_headers,
    ).json()
    assert len(pools) == 1
    assert len(pools[0]["maps"]) == 9
    assert pools[0]["source_snapshot_id"]

    for team in teams:
        relation = client.post(
            f"/api/v1/competitions/{competition['id']}/teams",
            headers=analyst_headers,
            json={"team_id": team["id"], "confirmed": True},
        )
        assert relation.status_code == 201, relation.text

    global_teams = client.get("/api/v1/teams", headers=analyst_headers).json()
    assert {team["id"] for team in teams} <= {team["id"] for team in global_teams}

    match_response = client.post(
        "/api/v1/matches",
        headers=analyst_headers,
        json={
            "competition_id": competition["id"],
            "team_a_id": teams[0]["id"],
            "team_b_id": teams[1]["id"],
            "scheduled_at": datetime.now(UTC).isoformat(),
            "best_of": 3,
            "rules_version": "BO3-v2.1-alpha",
            "map_pool_version_id": pools[0]["id"],
            "data_snapshot_id": pools[0]["source_snapshot_id"],
            "stage": "Playoffs",
            "external_ref": f"r6tv:{suffix}",
            "match_maps": event_map_pool[:7],
        },
    )
    assert match_response.status_code == 201, match_response.text
    created_match = match_response.json()
    assert created_match["external_ref"] == f"r6tv:{suffix}"
    assert created_match["map_pool_version_id"] != pools[0]["id"]

    match_pools = client.get(
        f"/api/v1/map-pools?competition_id={competition['id']}",
        headers=analyst_headers,
    ).json()
    assert any(len(pool["maps"]) == 7 for pool in match_pools)

    nine_map_match = client.post(
        "/api/v1/matches",
        headers=analyst_headers,
        json={
            "competition_id": competition["id"],
            "team_a_id": teams[0]["id"],
            "team_b_id": teams[1]["id"],
            "scheduled_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            "best_of": 3,
            "rules_version": "BO3-v2.2-nine-map",
            "map_pool_version_id": pools[0]["id"],
            "data_snapshot_id": pools[0]["source_snapshot_id"],
            "stage": "Nine Map",
            "external_ref": f"r6tv:nine-{suffix}",
        },
    )
    assert nine_map_match.status_code == 201, nine_map_match.text
    assert nine_map_match.json()["map_pool_version_id"] == pools[0]["id"]

    customized_pool = client.post(
        f"/api/v1/competitions/{competition['id']}/map-pools",
        headers=analyst_headers,
        json={
            "version": f"custom-pool-{suffix}",
            "maps": event_map_pool[:7],
        },
    )
    assert customized_pool.status_code == 201, customized_pool.text
    assert customized_pool.json()["maps"] == event_map_pool[:7]
    refreshed_pools = client.get(
        f"/api/v1/map-pools?competition_id={competition['id']}",
        headers=analyst_headers,
    ).json()
    assert refreshed_pools[0]["version"] == f"custom-pool-{suffix}"

    duplicate = client.post(
        "/api/v1/matches",
        headers=analyst_headers,
        json={
            "competition_id": competition["id"],
            "team_a_id": teams[1]["id"],
            "team_b_id": teams[0]["id"],
            "scheduled_at": datetime.now(UTC).isoformat(),
            "best_of": 3,
            "rules_version": "BO3-v2.1-alpha",
            "map_pool_version_id": pools[0]["id"],
            "data_snapshot_id": pools[0]["source_snapshot_id"],
            "external_ref": f"r6tv:{suffix}",
            "match_maps": event_map_pool[:7],
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "match_external_ref_exists"

    auto_roster = client.post(
        f"/api/v1/competitions/{competition['id']}/teams/auto-import",
        headers=analyst_headers,
    )
    assert auto_roster.status_code == 409
    assert auto_roster.json()["detail"]["code"] == "liquipedia_api_not_configured"


def test_analyst_can_create_edit_and_delete_tactic_primary_labels(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    suffix = uuid4().hex[:6].upper()
    created = client.post(
        "/api/v1/tactics/taxonomies",
        headers=analyst_headers,
        json={
            "version": "TAX-3.2",
            "code": f"CUSTOM_{suffix}",
            "label": f"自定义主标签 {suffix}",
            "description": "Analyst-managed primary label",
        },
    )
    assert created.status_code == 201, created.text
    taxonomy_id = created.json()["id"]

    updated = client.patch(
        f"/api/v1/tactics/taxonomies/{taxonomy_id}",
        headers=analyst_headers,
        json={"label": f"更新标签 {suffix}"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["label"] == f"更新标签 {suffix}"

    labels = client.get(
        "/api/v1/tactics/taxonomies",
        headers=analyst_headers,
    ).json()
    assert any(item["id"] == taxonomy_id for item in labels)

    deleted = client.delete(
        f"/api/v1/tactics/taxonomies/{taxonomy_id}",
        headers=analyst_headers,
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["action"] == "deleted"


def test_analyst_can_archive_events_and_global_teams(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    suffix = uuid4().hex[:8]
    team = client.post(
        "/api/v1/teams",
        headers=analyst_headers,
        json={
            "name": f"Deletion Test Team {suffix}",
            "short_name": f"DT{suffix[:4]}",
            "region": "International",
            "aliases": [],
        },
    )
    assert team.status_code == 201, team.text
    team_id = team.json()["id"]

    competition = client.post(
        "/api/v1/competitions",
        headers=analyst_headers,
        json={
            "slug": f"deletion-test-{suffix}",
            "name": f"Deletion Test Event {suffix}",
            "map_pool": [
                "bank",
                "border",
                "chalet",
                "clubhouse",
                "fortress",
                "kafe-dostoyevsky",
                "lair",
            ],
        },
    )
    assert competition.status_code == 201, competition.text
    competition_id = competition.json()["id"]

    relation = client.post(
        f"/api/v1/competitions/{competition_id}/teams",
        headers=analyst_headers,
        json={"team_id": team_id, "confirmed": True},
    )
    assert relation.status_code == 201

    deleted_team = client.delete(
        f"/api/v1/teams/{team_id}",
        headers=analyst_headers,
    )
    assert deleted_team.status_code == 200
    assert deleted_team.json()["is_active"] is False
    assert team_id not in {
        item["id"] for item in client.get("/api/v1/teams", headers=analyst_headers).json()
    }
    assert team_id in {
        item["id"]
        for item in client.get(
            "/api/v1/teams?include_inactive=true",
            headers=analyst_headers,
        ).json()
    }

    deleted_competition = client.delete(
        f"/api/v1/competitions/{competition_id}",
        headers=analyst_headers,
    )
    assert deleted_competition.status_code == 200
    assert deleted_competition.json()["status"] == "deleted"
    assert competition_id not in {
        item["id"]
        for item in client.get("/api/v1/competitions", headers=analyst_headers).json()
    }
    assert competition_id in {
        item["id"]
        for item in client.get(
            "/api/v1/competitions?include_deleted=true",
            headers=analyst_headers,
        ).json()
    }


def test_tactic_create_dual_review_and_update(
    client: TestClient,
    analyst_headers: dict[str, str],
    second_analyst_headers: dict[str, str],
) -> None:
    teams = client.get("/api/v1/teams", headers=analyst_headers).json()
    taxonomy = client.get("/api/v1/tactics/taxonomies", headers=analyst_headers).json()[0]
    created = client.post(
        "/api/v1/tactics",
        headers=analyst_headers,
        json={
            "team_id": teams[0]["id"],
            "opponent_team_id": teams[1]["id"],
            "map_id": "chalet",
            "side": "attack",
            "lineup": ["Lion", "Dokkaebi", "Sens", "Ace", "Hibana"],
            "player_lineup": [
                "PlayerOne",
                "PlayerTwo",
                "PlayerThree",
                "PlayerFour",
                "PlayerFive",
            ],
            "sample_count": 17,
            "win_count": 11,
            "loss_count": 6,
            "tactic_type": taxonomy["label"],
            "target_site": "2F",
            "tempo": "mid",
            "description": "Integration test tactic.",
            "style_epoch": teams[0]["default_style_epoch"],
            "taxonomy_version": taxonomy["version"],
            "ban_context": ["Mute", "Castle"],
        },
    )
    assert created.status_code == 201, created.text
    tactic = created.json()
    assert tactic["player_lineup"] == [
        "PlayerOne",
        "PlayerTwo",
        "PlayerThree",
        "PlayerFour",
        "PlayerFive",
    ]
    assert tactic["sample_count"] == 17
    assert tactic["win_count"] == 11
    assert tactic["loss_count"] == 6
    detail = client.get(f"/api/v1/tactics/{tactic['id']}", headers=analyst_headers)
    assert detail.status_code == 200
    assert detail.json()["record"]["id"] == tactic["id"]
    review_without_evidence = client.post(
        f"/api/v1/tactics/{tactic['id']}/review",
        headers=analyst_headers,
        json={"decision": "accepted", "reason": "Evidence must exist first"},
    )
    assert review_without_evidence.status_code == 409
    assert review_without_evidence.json()["detail"]["code"] == "tactic_evidence_required"
    evidence = client.post(
        f"/api/v1/tactics/{tactic['id']}/evidence",
        headers=analyst_headers,
        json={
            "evidence_type": "vod",
            "uri": "fixture://vod/integration-review",
            "timestamp_seconds": 142,
            "transcript": "Synthetic review evidence.",
        },
    )
    assert evidence.status_code == 201, evidence.text
    assert len(evidence.json()["evidence_hash"]) >= 16
    first_review = client.post(
        f"/api/v1/tactics/{tactic['id']}/review",
        headers=analyst_headers,
        json={"decision": "accepted", "reason": "First review"},
    )
    assert first_review.status_code == 200
    assert first_review.json()["review_status"] == "needs_review"
    second_review = client.post(
        f"/api/v1/tactics/{tactic['id']}/review",
        headers=second_analyst_headers,
        json={"decision": "accepted", "reason": "Second review"},
    )
    assert second_review.status_code == 200
    assert second_review.json()["review_status"] == "verified"
    reviewed_detail = client.get(f"/api/v1/tactics/{tactic['id']}", headers=analyst_headers)
    assert reviewed_detail.json()["evidence"][0]["review_status"] == "verified"
    search = client.get(
        f"/api/v1/tactics/evidence/search?team_id={teams[0]['id']}&map_id=chalet",
        headers=analyst_headers,
    )
    assert search.status_code == 200, search.text
    assert any(item["tactic"]["id"] == tactic["id"] for item in search.json())
    with SessionLocal() as db:
        labels = db.scalars(
            select(TacticLabel).where(TacticLabel.tactic_record_id == UUID(tactic["id"]))
        ).all()
        assert labels and all(label.reviewed for label in labels)
    updated = client.patch(
        f"/api/v1/tactics/{tactic['id']}",
        headers=analyst_headers,
        json={
            "description": "Corrected integration tactic.",
            "tempo": "late",
            "sample_count": 21,
            "win_count": 13,
            "loss_count": 8,
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["review_status"] == "needs_review"
    assert updated.json()["sample_count"] == 21
    assert updated.json()["win_count"] == 13
    assert updated.json()["loss_count"] == 8

    incomplete_outcomes = client.patch(
        f"/api/v1/tactics/{tactic['id']}",
        headers=analyst_headers,
        json={"win_count": 2},
    )
    assert incomplete_outcomes.status_code == 422


def test_tactic_csv_import_preview_and_commit(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    teams = client.get("/api/v1/teams", headers=analyst_headers).json()
    taxonomy = client.get("/api/v1/tactics/taxonomies", headers=analyst_headers).json()[0]
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "team_short_name",
            "opponent_short_name",
            "map_id",
            "side",
            "lineup",
            "tactic_type",
            "target_site",
            "tempo",
            "taxonomy_version",
        ]
    )
    writer.writerow(
        [
            teams[0]["short_name"],
            teams[1]["short_name"],
            "chalet",
            "attack",
            "Lion|Dokkaebi|Sens|Ace|Hibana",
            taxonomy["label"],
            "2F",
            "mid",
            taxonomy["version"],
        ]
    )
    writer.writerow(
        [
            teams[0]["short_name"],
            teams[0]["short_name"],
            "chalet",
            "defense",
            "Mute|Castle|Pulse|Valkyrie|Caveira",
            taxonomy["label"],
            "1F",
            "slow",
            taxonomy["version"],
        ]
    )
    content = output.getvalue().encode()
    preview = client.post(
        "/api/v1/tactics/import/file",
        headers=analyst_headers,
        data={"commit": "false"},
        files={"file": ("tactics.csv", content, "text/csv")},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["status"] == "partial"
    assert preview.json()["success_count"] == 1
    assert preview.json()["failure_count"] == 1
    assert preview.json()["new_count"] == 1
    assert preview.json()["error_count"] == 1
    assert preview.json()["snapshot_id"] is None

    committed = client.post(
        "/api/v1/tactics/import/file",
        headers=analyst_headers,
        data={"commit": "true"},
        files={"file": ("tactics.csv", content, "text/csv")},
    )
    assert committed.status_code == 200, committed.text
    body = committed.json()
    assert body["status"] == "partial"
    assert body["success_count"] == 1
    assert body["snapshot_id"] is not None
    assert any(row.get("result") == "committed" for row in body["rows"])


def test_seeded_veto_history_replays_with_zero_rule_errors(client: TestClient) -> None:
    _ = client
    with SessionLocal() as db:
        states = db.scalars(select(VetoState)).all()
        actions = {action.veto_state_id: action for action in db.scalars(select(VetoAction)).all()}
    replay_states = [state for state in states if state.id in actions]
    assert len(replay_states) >= 100
    for stored in replay_states:
        data = dict(stored.state_json)
        assert data.pop("state_hash") == stored.state_hash
        state = BPState(
            match_id=UUID(data["match_id"]),
            team_a_id=UUID(data["team_a_id"]),
            team_b_id=UUID(data["team_b_id"]),
            rules_version=data["rules_version"],
            sequence_index=data["sequence_index"],
            remaining_maps=data["remaining_maps"],
            selected_maps=data["selected_maps"],
            map_side_assignments=data["map_side_assignments"],
            side_chooser=data["side_chooser"],
            actor=data["actor"],
            completed=data["completed"],
            ot_side_chooser=data.get("ot_side_chooser"),
            history=data["history"],
        )
        action = actions[stored.id]
        assert action.action_json["action_id"] in {
            candidate["action_id"] for candidate in legal_actions(state)
        }
        next_state = apply_action(state, action.action_json)
        assert next_state.sequence_index == state.sequence_index + 1


def test_model_rollback_moves_the_unique_production_pointer() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        actor = User(
            username="rollback-analyst",
            display_name="Rollback Analyst",
            role="analyst",
            password_hash=hash_password("Rollback!2026"),
        )
        db.add(actor)
        db.flush()
        current = ModelRun(
            model_type="map_probability",
            version=f"rollback-current-{uuid4()}",
            algorithm="beta-binomial",
            status="production",
            metrics_json={"formal_release_gate_met": True},
            model_card_json={"summary": "test production model"},
        )
        target = ModelRun(
            model_type="map_probability",
            version=f"rollback-target-{uuid4()}",
            algorithm="beta-binomial",
            status="rolled_back",
            metrics_json={"formal_release_gate_met": True},
            model_card_json={"summary": "test rollback target"},
        )
        db.add_all([current, target])
        db.flush()
        db.add(
            ModelRelease(
                model_type="map_probability",
                model_run_id=current.id,
                previous_model_run_id=target.id,
                stage="production",
                is_production_pointer=True,
                approver_id=actor.id,
                reason="test setup",
                evidence_json={"test": True},
            )
        )
        db.add(
            ModelRelease(
                model_type="map_probability",
                model_run_id=target.id,
                stage="production",
                is_production_pointer=False,
                approver_id=actor.id,
                reason="prior production history",
                evidence_json={"test": True},
            )
        )
        db.commit()

        release = rollback_model(
            db,
            model_type="map_probability",
            target_model_run_id=target.id,
            reason="validator regression",
            actor=actor,
        )
        db.refresh(current)
        db.refresh(target)
        assert release.is_production_pointer is True
        assert release.previous_model_run_id == current.id
        assert current.status == "rolled_back"
        assert target.status == "production"
        second_pointer = ModelRelease(
            model_type="map_probability",
            model_run_id=current.id,
            stage="production",
            is_production_pointer=True,
            approver_id=actor.id,
            reason="duplicate pointer must fail",
        )
        db.add(second_pointer)
        with pytest.raises(IntegrityError):
            db.commit()

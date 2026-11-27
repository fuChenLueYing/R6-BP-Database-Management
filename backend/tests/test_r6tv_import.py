import io
import os
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import (
    Competition,
    MapPoolVersion,
    MapResult,
    Match,
    OperatorBan,
    Round,
    SourceSnapshot,
    Team,
    VetoAction,
    VetoState,
)

REAL_R6TV_EXPORT_PATH = Path(
    os.environ.get("MAPBP_R6TV_REAL_EXPORT")
    or Path(__file__).parent / "fixtures" / "r6tv_9115.zip"
)


def _fixture_match(
    *,
    external_match_id: str = "12345",
    team_names: tuple[str, str] | None = None,
    team_short_names: tuple[str, str] | None = None,
) -> tuple[str, str]:
    suffix = uuid4().hex[:8]
    with SessionLocal() as db:
        competition = Competition(
            slug=f"r6tv-test-{suffix}",
            name=f"R6TV Test Event {suffix}",
            status="active",
            license_status="test",
        )
        team_a = Team(
            name=team_names[0] if team_names else f"R6TV Alpha {suffix}",
            short_name=team_short_names[0] if team_short_names else f"R6A{suffix[:4]}",
            region="TEST",
            aliases=[],
        )
        team_b = Team(
            name=team_names[1] if team_names else f"R6TV Bravo {suffix}",
            short_name=team_short_names[1] if team_short_names else f"R6B{suffix[:4]}",
            region="TEST",
            aliases=[],
        )
        snapshot = SourceSnapshot(
            source_type="fixture",
            retrieved_at=datetime.now(UTC),
            source_revision=f"fixture-{suffix}",
            content_hash=f"fixture-{suffix}",
            parser_version="test",
            as_of_time=datetime.now(UTC),
            payload_json={},
            status="verified",
            license_status="test",
        )
        db.add_all([competition, team_a, team_b, snapshot])
        db.flush()
        pool = MapPoolVersion(
            competition_id=competition.id,
            version=f"pool-{suffix}",
            maps=[
                "Clubhouse",
                "Bank",
                "Border",
                "Chalet",
                "Kafe Dostoyevsky",
                "Lair",
                "Villa",
            ],
            active_from=datetime.now(UTC),
            source_snapshot_id=snapshot.id,
        )
        db.add(pool)
        db.flush()
        match = Match(
            competition_id=competition.id,
            team_a_id=team_a.id,
            team_b_id=team_b.id,
            scheduled_at=datetime.now(UTC),
            best_of=3,
            rules_version="BO3-v2.1-alpha",
            map_pool_version_id=pool.id,
            data_snapshot_id=snapshot.id,
            stage="Test",
            status="completed",
            external_ref=f"r6tv:{external_match_id}",
        )
        db.add(match)
        db.commit()
        return str(competition.id), str(match.id)


def _r6tv_zip(match_id: str = "12345") -> bytes:
    rounds = "\n".join(
        [
            (
                "game,map,round,winner_team_index,attacking_team_index,"
                "site,outcome"
            ),
            "1,Clubhouse,1,1,0,B Church,defuse",
            "2,Bank,1,0,1,Open Area,elimination",
        ]
    )
    operators = "\n".join(
        [
            "game,map,round,team_index,operator,action",
            "1,Clubhouse,1,0,Kaid,ban",
            "1,Clubhouse,1,0,Ash,pick",
            "2,Bank,1,1,Mira,ban",
        ]
    )
    veto = "\n".join(
        [
            "sequence,team_index,action,map",
            "1,0,ban,NightHaven Labs",
            "2,1,pick,Bank",
            "3,,decider,Villa",
        ]
    )
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("rounds.csv", rounds)
        archive.writestr("operators.csv", operators)
        archive.writestr("veto.csv", veto)
    return output.getvalue()


def test_r6tv_zip_batch_preview_commit_and_idempotency(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    competition_id, match_id = _fixture_match()
    package = _r6tv_zip()
    endpoint = "/api/v1/imports/r6tv/zip-batch"

    preview = client.post(
        endpoint,
        headers=analyst_headers,
        data={
            "competition_id": competition_id,
            "commit": "false",
            "rights_attested": "false",
        },
        files=[("files", ("r6tv_12345.zip", package, "application/zip"))],
    )
    assert preview.status_code == 200, preview.text
    preview_body = preview.json()
    assert preview_body["status"] == "succeeded", preview.text
    assert preview_body["success_count"] == 1
    assert preview_body["snapshot_id"] is None

    rejected_commit = client.post(
        endpoint,
        headers=analyst_headers,
        data={
            "competition_id": competition_id,
            "commit": "true",
            "rights_attested": "false",
        },
        files=[("files", ("r6tv_12345.zip", package, "application/zip"))],
    )
    assert rejected_commit.status_code == 422
    assert rejected_commit.json()["detail"]["code"] == "rights_attestation_required_for_commit"

    committed = client.post(
        endpoint,
        headers=analyst_headers,
        data={
            "competition_id": competition_id,
            "commit": "true",
            "rights_attested": "true",
        },
        files=[("files", ("r6tv_12345.zip", package, "application/zip"))],
    )
    assert committed.status_code == 200, committed.text
    committed_body = committed.json()
    assert committed_body["status"] == "succeeded"
    assert committed_body["snapshot_id"]
    assert committed_body["new_count"] >= 7
    assert committed_body["cleanup"]["raw_files_persisted"] is False
    assert committed_body["cleanup"]["upload_handles_closed"] is True
    job_detail = client.get(
        f"/api/v1/ingest/jobs/{committed_body['job_id']}",
        headers=analyst_headers,
    )
    assert job_detail.status_code == 200
    assert job_detail.json()["details_json"]["raw_files_persisted"] is False
    assert job_detail.json()["details_json"]["temporary_extraction_created"] is False
    assert (
        job_detail.json()["details_json"]["cleanup_policy"]
        == "memory_only_and_upload_handle_closed"
    )

    replay = client.post(
        endpoint,
        headers=analyst_headers,
        data={
            "competition_id": competition_id,
            "commit": "true",
            "rights_attested": "true",
        },
        files=[("files", ("r6tv_12345.zip", package, "application/zip"))],
    )
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True

    with SessionLocal() as db:
        match_uuid = db.scalar(select(Match.id).where(Match.id == UUID(match_id)))
        assert db.scalar(
            select(func.count()).select_from(MapResult).where(MapResult.match_id == match_uuid)
        ) == 2
        assert db.scalar(
            select(func.count())
            .select_from(Round)
            .join(MapResult, Round.map_result_id == MapResult.id)
            .where(MapResult.match_id == match_uuid)
        ) == 2
        assert db.scalar(
            select(func.count())
            .select_from(OperatorBan)
            .join(Round, OperatorBan.round_id == Round.id)
            .join(MapResult, Round.map_result_id == MapResult.id)
            .where(MapResult.match_id == match_uuid)
        ) == 3
        assert db.scalar(
            select(func.count())
            .select_from(VetoAction)
            .join(VetoState, VetoAction.veto_state_id == VetoState.id)
            .where(VetoState.match_id == match_uuid)
        ) == 2


def test_r6tv_zip_batch_rejects_guest(
    client: TestClient,
    guest_headers: dict[str, str],
) -> None:
    response = client.post(
        "/api/v1/imports/r6tv/zip-batch",
        headers=guest_headers,
        data={
            "competition_id": str(uuid4()),
            "commit": "false",
            "rights_attested": "false",
        },
        files=[("files", ("r6tv_12345.zip", _r6tv_zip(), "application/zip"))],
    )
    assert response.status_code == 403


def test_r6tv_zip_batch_rejects_duplicate_packages(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    competition_id, _ = _fixture_match()
    package = _r6tv_zip()
    response = client.post(
        "/api/v1/imports/r6tv/zip-batch",
        headers=analyst_headers,
        data={
            "competition_id": competition_id,
            "commit": "false",
            "rights_attested": "false",
        },
        files=[
            ("files", ("r6tv_12345.zip", package, "application/zip")),
            ("files", ("copy-r6tv_12345.zip", package, "application/zip")),
        ],
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "duplicate_zip_in_batch"


def test_r6tv_zip_batch_reports_unmapped_match_without_persisting_package(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    competition_id, _ = _fixture_match()
    package = _r6tv_zip("999999")
    response = client.post(
        "/api/v1/imports/r6tv/zip-batch",
        headers=analyst_headers,
        data={
            "competition_id": competition_id,
            "commit": "true",
            "rights_attested": "true",
        },
        files=[("files", ("r6tv_999999.zip", package, "application/zip"))],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "failed"
    assert body["failure_count"] == 1
    assert body["snapshot_id"] is None
    assert body["rows"][0]["cleanup"] == "memory_released"


@pytest.mark.skipif(
    not REAL_R6TV_EXPORT_PATH.is_file(),
    reason="real R6TV export fixture was not supplied",
)
def test_real_r6tv_9115_export_preview_and_commit(
    client: TestClient,
    analyst_headers: dict[str, str],
) -> None:
    competition_id, match_id = _fixture_match(
        external_match_id="9115",
        team_names=("DarkZero", "FaZe Clan"),
        team_short_names=("DARKZERO", "FAZE"),
    )
    package = REAL_R6TV_EXPORT_PATH.read_bytes()
    endpoint = "/api/v1/imports/r6tv/zip-batch"
    form = {
        "competition_id": competition_id,
        "rights_attested": "true",
    }

    preview = client.post(
        endpoint,
        headers=analyst_headers,
        data={**form, "commit": "false"},
        files=[("files", ("r6tv_9115.zip", package, "application/zip"))],
    )
    assert preview.status_code == 200, preview.text
    preview_body = preview.json()
    assert preview_body["status"] == "succeeded", preview.text
    assert preview_body["rows"][0]["counts"] == {
        "maps": 3,
        "rounds": 37,
        "operator_events": 370,
        "veto_actions": 0,
        "veto_decider": None,
    }
    assert "map_veto_file_not_present" in preview_body["rows"][0]["warnings"]

    committed = client.post(
        endpoint,
        headers=analyst_headers,
        data={**form, "commit": "true"},
        files=[("files", ("r6tv_9115.zip", package, "application/zip"))],
    )
    assert committed.status_code == 200, committed.text
    body = committed.json()
    assert body["status"] == "succeeded"
    assert body["new_count"] == 410
    assert body["failure_count"] == 0
    assert body["snapshot_id"]

    with SessionLocal() as db:
        match_uuid = UUID(match_id)
        assert db.scalar(
            select(func.count()).select_from(MapResult).where(MapResult.match_id == match_uuid)
        ) == 3
        assert db.scalar(
            select(func.count())
            .select_from(Round)
            .join(MapResult, Round.map_result_id == MapResult.id)
            .where(MapResult.match_id == match_uuid)
        ) == 37
        assert db.scalar(
            select(func.count())
            .select_from(OperatorBan)
            .join(Round, OperatorBan.round_id == Round.id)
            .join(MapResult, Round.map_result_id == MapResult.id)
            .where(MapResult.match_id == match_uuid)
        ) == 370

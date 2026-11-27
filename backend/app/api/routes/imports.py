import csv
import hashlib
import io
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from openpyxl import load_workbook
from sqlalchemy import func, select

from app.deps import AnalystUser, DbSession
from app.domain.bp_rules import start_state
from app.models import (
    Competition,
    CompetitionTeam,
    IngestJob,
    MapPoolVersion,
    MapResult,
    Match,
    Round,
    SourceSnapshot,
    Team,
    VetoState,
)
from app.schemas import ManualImportResult, ManualTeamImportRequest, ManualTeamRow
from app.services.audit import append_audit_event
from app.services.manual_import import import_competition_teams
from app.services.r6tv_import import (
    MAX_BATCH_BYTES,
    MAX_ZIP_BYTES,
    R6tvImportError,
    import_r6tv_zip_batch,
)
from app.utils import stable_hash

router = APIRouter(prefix="/api/v1/imports", tags=["手工导入"])


@router.post("/r6tv/zip-batch", response_model=ManualImportResult)
def import_r6tv_zip_batch_route(
    db: DbSession,
    actor: AnalystUser,
    competition_id: UUID = Form(),
    commit: bool = Form(default=False),
    rights_attested: bool = Form(default=False),
    files: list[UploadFile] = File(),
) -> dict:
    uploads: list[tuple[str, bytes]] = []
    batch_bytes = 0
    try:
        for upload in files:
            filename = upload.filename or "r6tv-export.zip"
            content = upload.file.read(MAX_ZIP_BYTES + 1)
            if len(content) > MAX_ZIP_BYTES:
                raise R6tvImportError(f"{filename}: zip_exceeds_12mb")
            batch_bytes += len(content)
            if batch_bytes > MAX_BATCH_BYTES:
                raise R6tvImportError("batch_exceeds_100mb")
            uploads.append((filename, content))
        return import_r6tv_zip_batch(
            db,
            competition_id=competition_id,
            uploads=uploads,
            actor=actor,
            commit=commit,
            rights_attested=rights_attested,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail={"code": str(exc)}) from exc
    except R6tvImportError as exc:
        raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc
    finally:
        for upload in files:
            upload.file.close()


@router.post("/competition-teams", response_model=ManualImportResult)
def import_team_rows(
    request: ManualTeamImportRequest,
    db: DbSession,
    actor: AnalystUser,
) -> dict:
    try:
        return import_competition_teams(db, request=request, actor=actor)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail={"code": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc


def _split_aliases(value: object) -> list[str]:
    text = str(value or "").strip()
    if not text:
        return []
    for separator in ("|", "；", ";"):
        text = text.replace(separator, ",")
    return [item.strip() for item in text.split(",") if item.strip()]


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _parse_csv(content: bytes) -> list[ManualTeamRow]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("csv_must_use_utf8") from exc
    reader = csv.DictReader(io.StringIO(text))
    required = {"team_name", "team_short_name", "region"}
    if not reader.fieldnames or not required <= set(reader.fieldnames):
        raise ValueError("csv_missing_required_columns")
    return [
        ManualTeamRow(
            team_name=str(row["team_name"]).strip(),
            team_short_name=str(row["team_short_name"]).strip(),
            region=str(row["region"]).strip(),
            aliases=_split_aliases(row.get("aliases")),
            confirmed=str(row.get("confirmed", "true")).strip().lower() not in {"false", "0", "no"},
        )
        for row in reader
        if any((value or "").strip() for value in row.values())
    ]


def _parse_xlsx(content: bytes) -> list[ManualTeamRow]:
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    sheet = workbook.active
    if sheet is None:
        raise ValueError("xlsx_has_no_active_sheet")
    values = list(sheet.iter_rows(values_only=True))
    if not values:
        raise ValueError("xlsx_has_no_rows")
    headers = [str(value or "").strip() for value in values[0]]
    required = {"team_name", "team_short_name", "region"}
    if not required <= set(headers):
        raise ValueError("xlsx_missing_required_columns")
    rows: list[ManualTeamRow] = []
    for values_row in values[1:]:
        row = dict(zip(headers, values_row, strict=False))
        if not any(value is not None and str(value).strip() for value in values_row):
            continue
        rows.append(
            ManualTeamRow(
                team_name=str(row["team_name"]).strip(),
                team_short_name=str(row["team_short_name"]).strip(),
                region=str(row["region"]).strip(),
                aliases=_split_aliases(row.get("aliases")),
                confirmed=str(row.get("confirmed", "true")).strip().lower()
                not in {"false", "0", "no"},
            )
        )
    return rows


@router.post("/competition-teams/file", response_model=ManualImportResult)
def import_team_file(
    db: DbSession,
    actor: AnalystUser,
    competition_id: UUID = Form(),
    commit: bool = Form(default=False),
    file: UploadFile = File(),
) -> dict:
    filename = file.filename or "manual-upload"
    suffix = filename.casefold().rsplit(".", 1)[-1] if "." in filename else ""
    if suffix not in {"csv", "xlsx"}:
        raise HTTPException(status_code=415, detail={"code": "unsupported_file_type"})
    content = file.file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail={"code": "file_exceeds_5mb"})
    try:
        rows = _parse_csv(content) if suffix == "csv" else _parse_xlsx(content)
        request = ManualTeamImportRequest(
            competition_id=competition_id,
            rows=rows,
            commit=commit,
            source_name=filename,
            idempotency_key=(
                "file-import:"
                + stable_hash(
                    {
                        "file": filename,
                        "content": hashlib.sha256(content).hexdigest(),
                        "commit": commit,
                    }
                )
            ),
        )
        return import_competition_teams(db, request=request, actor=actor)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail={"code": str(exc)}) from exc
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc


def _read_upload(file: UploadFile, required: set[str]) -> tuple[str, bytes, list[dict]]:
    filename = file.filename or "manual-upload"
    suffix = filename.casefold().rsplit(".", 1)[-1] if "." in filename else ""
    if suffix not in {"csv", "xlsx"}:
        raise HTTPException(status_code=415, detail={"code": "unsupported_file_type"})
    content = file.file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail={"code": "file_exceeds_5mb"})
    try:
        if suffix == "csv":
            text = content.decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(text))
            if not reader.fieldnames or not required <= set(reader.fieldnames):
                raise ValueError("csv_missing_required_columns")
            rows = [
                dict(row)
                for row in reader
                if any(str(value or "").strip() for value in row.values())
            ]
        else:
            workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            sheet = workbook.active
            if sheet is None:
                raise ValueError("xlsx_has_no_active_sheet")
            values = list(sheet.iter_rows(values_only=True))
            if not values:
                raise ValueError("xlsx_has_no_rows")
            headers = [str(value or "").strip() for value in values[0]]
            if not required <= set(headers):
                raise ValueError("xlsx_missing_required_columns")
            rows = [
                dict(zip(headers, row, strict=False))
                for row in values[1:]
                if any(value is not None and str(value).strip() for value in row)
            ]
    except (UnicodeDecodeError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc
    return filename, content, rows


def _start_import_job(
    db: DbSession,
    *,
    actor: AnalystUser,
    job_type: str,
    filename: str,
    content_hash: str,
    commit: bool,
) -> tuple[IngestJob, bool]:
    key = f"{job_type}:{content_hash}:{commit}"
    existing = db.scalar(select(IngestJob).where(IngestJob.idempotency_key == key))
    if existing is not None:
        return existing, True
    now = datetime.now(UTC)
    job = IngestJob(
        channel="manual_only",
        job_type=job_type,
        idempotency_key=key,
        status="queued",
        input_hash=content_hash,
        created_by=actor.id,
        started_at=now,
        details_json={"manual_only": True, "source_name": filename, "commit": commit},
    )
    db.add(job)
    db.flush()
    return job, False


def _replay_result(job: IngestJob) -> dict:
    details = job.details_json or {}
    return {
        "job_id": job.id,
        "status": job.status,
        "idempotent_replay": True,
        "success_count": job.success_count,
        "failure_count": job.failure_count,
        "new_count": details.get("new_count", 0),
        "update_count": details.get("update_count", 0),
        "conflict_count": details.get("conflict_count", 0),
        "ignored_count": details.get("ignored_count", 0),
        "error_count": details.get("error_count", 0),
        "rows": details.get("rows", []),
        "snapshot_id": job.source_snapshot_id,
        "manual_only": True,
        "liquipedia_configured": False,
    }


def _finish_import_job(
    db: DbSession,
    *,
    job: IngestJob,
    rows: list[dict],
    replay: bool,
    commit: bool,
    actor: AnalystUser,
    snapshot_id: UUID | None = None,
) -> dict:
    errors = sum(row["result"] == "error" for row in rows)
    conflicts = sum(row["result"] == "conflict" for row in rows)
    ignored = sum(row["result"] in {"ignored", "existing"} for row in rows)
    success = sum(row["result"] in {"ready", "created"} for row in rows)
    job.status = (
        "failed"
        if not success and (errors or conflicts)
        else "partial"
        if errors or conflicts
        else "succeeded"
    )
    job.finished_at = datetime.now(UTC)
    job.success_count = success
    job.failure_count = errors + conflicts
    job.source_snapshot_id = snapshot_id
    job.details_json = {
        **job.details_json,
        "rows": rows,
        "new_count": success,
        "update_count": 0,
        "conflict_count": conflicts,
        "ignored_count": ignored,
        "error_count": errors,
        "preview_only": not commit,
    }
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action=f"{job.job_type}_commit" if commit else f"{job.job_type}_preview",
        object_type="ingest_job",
        object_id=job.id,
        result=job.status,
        reason="manual_file_import",
        after_value={
            "success_count": success,
            "failure_count": errors + conflicts,
            "ignored_count": ignored,
        },
        object_hash=job.input_hash,
    )
    db.commit()
    return {
        "job_id": job.id,
        "status": job.status,
        "idempotent_replay": replay,
        "success_count": success,
        "failure_count": errors + conflicts,
        "new_count": success if commit else 0,
        "update_count": 0,
        "conflict_count": conflicts,
        "ignored_count": ignored,
        "error_count": errors,
        "rows": rows,
        "snapshot_id": snapshot_id,
        "manual_only": True,
        "liquipedia_configured": False,
    }


def _match_team_from_key(
    teams: dict[str, Team],
    row: dict,
    key: str,
) -> Team:
    team = teams.get(str(row[key]).strip().casefold())
    if team is None:
        raise ValueError(f"{key}_must_reference_match_team")
    return team


@router.post("/matches/file", response_model=ManualImportResult)
def import_matches_file(
    db: DbSession,
    actor: AnalystUser,
    competition_id: UUID = Form(),
    commit: bool = Form(default=False),
    file: UploadFile = File(),
) -> dict:
    required = {
        "team_a_short_name",
        "team_b_short_name",
        "scheduled_at",
        "best_of",
        "rules_version",
        "map_pool_version",
        "data_snapshot_id",
    }
    filename, content, parsed_rows = _read_upload(file, required)
    competition = db.get(Competition, competition_id)
    if competition is None:
        raise HTTPException(status_code=404, detail={"code": "competition_not_found"})
    content_hash = hashlib.sha256(content).hexdigest()
    job, replay = _start_import_job(
        db,
        actor=actor,
        job_type="match_import",
        filename=filename,
        content_hash=content_hash,
        commit=commit,
    )
    if replay:
        return _replay_result(job)
    results = []
    snapshot_ids: set[UUID] = set()
    for index, row in enumerate(parsed_rows):
        try:
            team_a = db.scalar(
                select(Team).where(
                    func.lower(Team.short_name) == str(row["team_a_short_name"]).strip().casefold()
                )
            )
            team_b = db.scalar(
                select(Team).where(
                    func.lower(Team.short_name) == str(row["team_b_short_name"]).strip().casefold()
                )
            )
            if team_a is None or team_b is None or team_a.id == team_b.id:
                raise ValueError("match_teams_invalid")
            for team in (team_a, team_b):
                relation = db.scalar(
                    select(CompetitionTeam).where(
                        CompetitionTeam.competition_id == competition.id,
                        CompetitionTeam.team_id == team.id,
                        CompetitionTeam.confirmed.is_(True),
                    )
                )
                if relation is None:
                    raise ValueError("team_not_confirmed_for_competition")
            map_pool = db.scalar(
                select(MapPoolVersion).where(
                    MapPoolVersion.competition_id == competition.id,
                    MapPoolVersion.version == str(row["map_pool_version"]).strip(),
                )
            )
            if map_pool is None:
                raise ValueError("map_pool_not_found")
            snapshot = db.get(SourceSnapshot, UUID(str(row["data_snapshot_id"]).strip()))
            if snapshot is None or snapshot.status not in {"verified", "published"}:
                raise ValueError("data_snapshot_not_verified")
            scheduled_at = _as_utc(datetime.fromisoformat(str(row["scheduled_at"]).strip()))
            best_of = int(row["best_of"])
            if best_of not in {1, 3, 5}:
                raise ValueError("best_of_must_be_1_3_or_5")
            rules_version = str(row["rules_version"]).strip()
            if not rules_version.startswith(f"BO{best_of}-"):
                raise ValueError("rules_version_must_match_best_of")
            existing = db.scalar(
                select(Match).where(
                    Match.competition_id == competition.id,
                    Match.team_a_id == team_a.id,
                    Match.team_b_id == team_b.id,
                    Match.scheduled_at == scheduled_at,
                    Match.best_of == best_of,
                )
            )
            if existing:
                results.append(
                    {
                        "index": index,
                        "result": "existing",
                        "match_id": str(existing.id),
                    }
                )
                continue
            result_row = {
                "index": index,
                "result": "ready",
                "team_a_id": str(team_a.id),
                "team_b_id": str(team_b.id),
                "map_pool_version_id": str(map_pool.id),
                "data_snapshot_id": str(snapshot.id),
                "scheduled_at": scheduled_at.isoformat(),
                "best_of": best_of,
                "rules_version": rules_version,
            }
            if commit:
                match = Match(
                    competition_id=competition.id,
                    team_a_id=team_a.id,
                    team_b_id=team_b.id,
                    scheduled_at=scheduled_at,
                    best_of=best_of,
                    rules_version=rules_version,
                    map_pool_version_id=map_pool.id,
                    data_snapshot_id=snapshot.id,
                    stage=str(row.get("stage") or "").strip() or None,
                    status="scheduled",
                )
                db.add(match)
                db.flush()
                state = start_state(
                    match_id=match.id,
                    team_a_id=match.team_a_id,
                    team_b_id=match.team_b_id,
                    map_pool=map_pool.maps,
                    rules_version=rules_version,
                )
                db.add(
                    VetoState(
                        match_id=match.id,
                        data_snapshot_id=snapshot.id,
                        rules_version=rules_version,
                        sequence_index=state.sequence_index,
                        state_json=state.to_dict(),
                        state_hash=state.state_hash,
                        completed=False,
                    )
                )
                result_row["result"] = "created"
                result_row["match_id"] = str(match.id)
                snapshot_ids.add(snapshot.id)
            results.append(result_row)
        except (ValueError, TypeError, KeyError) as exc:
            results.append({"index": index, "result": "error", "code": str(exc)})
    return _finish_import_job(
        db,
        job=job,
        rows=results,
        replay=False,
        commit=commit,
        actor=actor,
        snapshot_id=next(iter(snapshot_ids), None),
    )


@router.post("/rounds/file", response_model=ManualImportResult)
def import_rounds_file(
    db: DbSession,
    actor: AnalystUser,
    commit: bool = Form(default=False),
    file: UploadFile = File(),
) -> dict:
    required = {
        "match_id",
        "map_id",
        "map_order",
        "map_winner_team_short_name",
        "team_a_rounds",
        "team_b_rounds",
        "round_number",
        "half",
        "attacker_team_short_name",
        "defender_team_short_name",
        "winner_team_short_name",
        "outcome",
        "score_a_before",
        "score_b_before",
        "as_of_time",
    }
    filename, content, parsed_rows = _read_upload(file, required)
    content_hash = hashlib.sha256(content).hexdigest()
    job, replay = _start_import_job(
        db,
        actor=actor,
        job_type="round_import",
        filename=filename,
        content_hash=content_hash,
        commit=commit,
    )
    if replay:
        return _replay_result(job)
    results = []
    snapshot_ids: set[UUID] = set()
    for index, row in enumerate(parsed_rows):
        try:
            match = db.get(Match, UUID(str(row["match_id"]).strip()))
            if match is None:
                raise ValueError("match_not_found")
            snapshot = db.get(SourceSnapshot, match.data_snapshot_id)
            if snapshot is None:
                raise ValueError("match_snapshot_not_found")
            teams = {
                team.short_name.casefold(): team
                for team in db.scalars(
                    select(Team).where(Team.id.in_([match.team_a_id, match.team_b_id]))
                ).all()
            }
            map_winner = _match_team_from_key(
                teams,
                row,
                "map_winner_team_short_name",
            )
            attacker = _match_team_from_key(
                teams,
                row,
                "attacker_team_short_name",
            )
            defender = _match_team_from_key(
                teams,
                row,
                "defender_team_short_name",
            )
            winner = _match_team_from_key(
                teams,
                row,
                "winner_team_short_name",
            )
            as_of_time = _as_utc(datetime.fromisoformat(str(row["as_of_time"]).strip()))
            if as_of_time > _as_utc(snapshot.as_of_time):
                raise ValueError("round_after_snapshot_cutoff")
            map_order = int(row["map_order"])
            map_result = db.scalar(
                select(MapResult).where(
                    MapResult.match_id == match.id,
                    MapResult.map_order == map_order,
                )
            )
            if map_result is not None and (
                map_result.map_id != str(row["map_id"]).strip()
                or map_result.winner_team_id != map_winner.id
            ):
                raise ValueError("map_result_conflict")
            existing_round = db.scalar(
                select(Round)
                .join(MapResult, Round.map_result_id == MapResult.id)
                .where(
                    MapResult.match_id == match.id,
                    MapResult.map_order == map_order,
                    Round.round_number == int(row["round_number"]),
                )
            )
            if existing_round:
                results.append(
                    {"index": index, "result": "existing", "round_id": str(existing_round.id)}
                )
                continue
            result_row = {
                "index": index,
                "result": "ready",
                "match_id": str(match.id),
                "map_id": str(row["map_id"]).strip(),
                "map_order": map_order,
                "round_number": int(row["round_number"]),
            }
            if commit:
                if map_result is None:
                    map_result = MapResult(
                        match_id=match.id,
                        map_id=str(row["map_id"]).strip(),
                        map_order=map_order,
                        team_a_rounds=int(row["team_a_rounds"]),
                        team_b_rounds=int(row["team_b_rounds"]),
                        winner_team_id=map_winner.id,
                        side_assignments={},
                        review_status="verified",
                        source_snapshot_id=snapshot.id,
                    )
                    db.add(map_result)
                    db.flush()
                round_row = Round(
                    map_result_id=map_result.id,
                    round_number=int(row["round_number"]),
                    half=int(row["half"]),
                    attacking_team_id=attacker.id,
                    defending_team_id=defender.id,
                    winner_team_id=winner.id,
                    outcome=str(row["outcome"]).strip(),
                    score_a_before=int(row["score_a_before"]),
                    score_b_before=int(row["score_b_before"]),
                    as_of_time=as_of_time,
                )
                db.add(round_row)
                db.flush()
                snapshot_ids.add(snapshot.id)
                result_row["result"] = "created"
                result_row["round_id"] = str(round_row.id)
            results.append(result_row)
        except (ValueError, TypeError, KeyError) as exc:
            results.append({"index": index, "result": "error", "code": str(exc)})
    return _finish_import_job(
        db,
        job=job,
        rows=results,
        replay=False,
        commit=commit,
        actor=actor,
        snapshot_id=next(iter(snapshot_ids), None),
    )

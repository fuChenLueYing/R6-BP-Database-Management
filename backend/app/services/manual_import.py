from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.catalog import Competition, CompetitionTeam, Team
from app.models.source import IngestJob, SourceSnapshot
from app.models.system import User
from app.schemas import ManualTeamImportRequest, ManualTeamRow
from app.services.audit import append_audit_event
from app.utils import stable_hash


def _job_result(job: IngestJob, *, replay: bool = False) -> dict:
    details = job.details_json or {}
    return {
        "job_id": job.id,
        "status": job.status,
        "idempotent_replay": replay,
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
        "liquipedia_configured": get_settings().liquipedia_configured,
    }


def validate_team_rows(rows: list[ManualTeamRow]) -> tuple[list[dict], list[dict]]:
    normalized: list[dict] = []
    errors: list[dict] = []
    seen: set[str] = set()
    for index, row in enumerate(rows):
        key = row.team_name.strip().casefold()
        if key in seen:
            errors.append({"index": index, "code": "duplicate_team_in_batch"})
            continue
        seen.add(key)
        normalized.append(
            {
                "index": index,
                "team_name": row.team_name.strip(),
                "team_short_name": row.team_short_name.strip(),
                "region": row.region.strip(),
                "aliases": sorted({alias.strip() for alias in row.aliases if alias.strip()}),
                "confirmed": row.confirmed,
            }
        )
    return normalized, errors


def import_competition_teams(
    db: Session,
    *,
    request: ManualTeamImportRequest,
    actor: User,
) -> dict:
    settings = get_settings()
    if settings.liquipedia_mode != "manual_only":
        raise ValueError("alpha_backend_only_supports_manual_only")

    competition = db.get(Competition, request.competition_id)
    if competition is None:
        raise LookupError("competition_not_found")

    normalized_rows, row_errors = validate_team_rows(request.rows)
    request_hash = stable_hash(
        {
            "competition_id": request.competition_id,
            "rows": [row.model_dump(mode="json") for row in request.rows],
            "commit": request.commit,
            "source": request.source_name,
        }
    )
    idempotency_key = request.idempotency_key or f"manual-teams:{request_hash}"
    existing = db.scalar(select(IngestJob).where(IngestJob.idempotency_key == idempotency_key))
    if existing is not None:
        return _job_result(existing, replay=True)

    now = datetime.now(UTC)
    job = IngestJob(
        channel="manual_only",
        job_type="competition_teams_import",
        idempotency_key=idempotency_key,
        status="queued",
        input_hash=request_hash,
        created_by=actor.id,
        started_at=now,
        details_json={
            "manual_only": True,
            "commit_requested": request.commit,
            "source_name": request.source_name,
            "competition_id": str(competition.id),
        },
    )
    db.add(job)
    db.flush()

    preview_rows: list[dict] = []
    ready_by_index: dict[int, str] = {}
    counts = {
        "new": 0,
        "update": 0,
        "conflict": 0,
        "ignored": 0,
    }
    for row in normalized_rows:
        existing_team = db.scalar(
            select(Team).where(func.lower(Team.name) == row["team_name"].casefold())
        )
        short_statement = select(Team).where(
            func.lower(Team.short_name) == row["team_short_name"].casefold()
        )
        if existing_team is not None:
            short_statement = short_statement.where(Team.id != existing_team.id)
        short_conflict = db.scalar(short_statement)
        if not row["confirmed"]:
            result = "ignored"
            counts["ignored"] += 1
        elif short_conflict is not None:
            result = "conflict"
            counts["conflict"] += 1
        elif existing_team is None:
            result = "new"
            counts["new"] += 1
            ready_by_index[row["index"]] = "new"
        else:
            result = "update"
            counts["update"] += 1
            ready_by_index[row["index"]] = "update"
        preview_rows.append({**row, "result": result})
    preview_rows.extend({"result": "rejected", **error} for error in row_errors)

    if not request.commit:
        job.status = "partial" if counts["conflict"] + len(row_errors) > 0 else "succeeded"
        job.finished_at = now
        job.success_count = counts["new"] + counts["update"]
        job.failure_count = counts["conflict"] + len(row_errors)
        job.details_json = {
            **job.details_json,
            "rows": preview_rows,
            "new_count": counts["new"],
            "update_count": counts["update"],
            "conflict_count": counts["conflict"],
            "ignored_count": counts["ignored"],
            "error_count": len(row_errors),
            "preview_only": True,
            "message": "校验预览成功；commit=true 才会写入正式视图",
        }
        append_audit_event(
            db,
            actor=actor,
            actor_name=actor.display_name,
            actor_role=actor.role,
            action="manual_import_preview",
            object_type="ingest_job",
            object_id=job.id,
            result="success",
            reason="manual_only_preview",
            after_value={"success_count": len(normalized_rows)},
        )
        db.commit()
        return _job_result(job)

    snapshot = SourceSnapshot(
        source_type="manual",
        source_url=None,
        retrieved_at=now,
        source_revision=f"manual-{job.id}",
        content_hash=request_hash,
        parser_version="manual-v1",
        as_of_time=now,
        payload_json={
            "manual_only": True,
            "source_name": request.source_name,
            "competition_id": str(competition.id),
            "rows": preview_rows,
        },
        status="staged",
        license_status="analyst_attestation",
        immutable=True,
    )
    db.add(snapshot)
    db.flush()

    successes = 0
    failures = counts["conflict"] + len(row_errors)
    result_rows: list[dict] = list(preview_rows)
    for row in normalized_rows:
        if row["index"] not in ready_by_index:
            continue
        team = db.scalar(select(Team).where(func.lower(Team.name) == row["team_name"].casefold()))
        if team is None:
            team = Team(
                name=row["team_name"],
                short_name=row["team_short_name"],
                region=row["region"],
                aliases=row["aliases"],
            )
            db.add(team)
            db.flush()
        else:
            merged_aliases = sorted(set(team.aliases) | set(row["aliases"]))
            team.short_name = row["team_short_name"]
            team.region = row["region"]
            team.aliases = merged_aliases

        relation = db.scalar(
            select(CompetitionTeam).where(
                CompetitionTeam.competition_id == competition.id,
                CompetitionTeam.team_id == team.id,
            )
        )
        if relation is None:
            relation = CompetitionTeam(
                competition_id=competition.id,
                team_id=team.id,
                confirmed=True,
                source_snapshot_id=snapshot.id,
                confirmed_at=now,
                confirmed_by=actor.id,
            )
            db.add(relation)
        else:
            relation.confirmed = True
            relation.source_snapshot_id = snapshot.id
            relation.confirmed_at = now
            relation.confirmed_by = actor.id
        successes += 1
        result_rows[row["index"]] = {
            **result_rows[row["index"]],
            "team_id": str(team.id),
            "result": "committed",
        }

    snapshot.status = "verified"
    snapshot.published_by = actor.id
    snapshot.published_at = now
    job.status = "succeeded" if failures == 0 else "partial"
    job.finished_at = now
    job.success_count = successes
    job.failure_count = failures
    job.source_snapshot_id = snapshot.id
    job.details_json = {
        **job.details_json,
        "rows": result_rows,
        "new_count": counts["new"],
        "update_count": counts["update"],
        "conflict_count": counts["conflict"],
        "ignored_count": counts["ignored"],
        "error_count": len(row_errors),
        "preview_only": False,
        "snapshot_id": str(snapshot.id),
    }
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="manual_import_commit",
        object_type="ingest_job",
        object_id=job.id,
        result=job.status,
        reason="manual_only_commit",
        after_value={
            "success_count": successes,
            "failure_count": failures,
            "snapshot_id": str(snapshot.id),
        },
        object_hash=request_hash,
    )
    db.commit()
    return _job_result(job)

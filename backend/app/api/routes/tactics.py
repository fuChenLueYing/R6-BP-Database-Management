import csv
import hashlib
import io
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from openpyxl import load_workbook
from pydantic import ValidationError
from sqlalchemy import func, select

from app.deps import AnalystUser, CurrentUser, DbSession
from app.models import (
    IngestJob,
    SourceSnapshot,
    TacticEvidence,
    TacticLabel,
    TacticRecord,
    TacticTaxonomy,
    Team,
)
from app.schemas import (
    TacticCreate,
    TacticEvidenceCreate,
    TacticEvidenceRead,
    TacticRead,
    TacticReviewRequest,
    TacticTaxonomyCreate,
    TacticTaxonomyUpdate,
    TacticUpdate,
)
from app.services.audit import append_audit_event
from app.utils import stable_hash

router = APIRouter(prefix="/api/v1/tactics", tags=["战术知识库"])


@router.get("", response_model=list[TacticRead])
def list_tactics(
    _: CurrentUser,
    db: DbSession,
    team_id: UUID | None = Query(default=None),
    map_id: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
) -> list[TacticRecord]:
    statement = select(TacticRecord).order_by(TacticRecord.created_at.desc())
    if team_id:
        statement = statement.where(TacticRecord.team_id == team_id)
    if map_id:
        statement = statement.where(TacticRecord.map_id == map_id)
    if review_status:
        statement = statement.where(TacticRecord.review_status == review_status)
    return list(db.scalars(statement).all())


@router.get("/taxonomies", response_model=list[dict])
def list_taxonomies(_: CurrentUser, db: DbSession, version: str = "TAX-3.2") -> list[dict]:
    rows = db.scalars(
        select(TacticTaxonomy)
        .where(TacticTaxonomy.version == version, TacticTaxonomy.is_active.is_(True))
        .order_by(TacticTaxonomy.code)
    ).all()
    return [
        {
            "id": str(row.id),
            "version": row.version,
            "parent_code": row.parent_code,
            "code": row.code,
            "label": row.label,
            "description": row.description,
        }
        for row in rows
    ]


@router.post("/taxonomies", response_model=dict, status_code=status.HTTP_201_CREATED)
def create_taxonomy(
    request: TacticTaxonomyCreate,
    db: DbSession,
    actor: AnalystUser,
) -> dict:
    code_exists = db.scalar(
        select(TacticTaxonomy).where(
            TacticTaxonomy.version == request.version,
            func.lower(TacticTaxonomy.code) == request.code.casefold(),
        )
    )
    if code_exists is not None:
        raise HTTPException(status_code=409, detail={"code": "taxonomy_code_exists"})
    label_exists = db.scalar(
        select(TacticTaxonomy).where(
            TacticTaxonomy.version == request.version,
            func.lower(TacticTaxonomy.label) == request.label.casefold(),
        )
    )
    if label_exists is not None:
        raise HTTPException(status_code=409, detail={"code": "taxonomy_label_exists"})
    if request.parent_code:
        parent = db.scalar(
            select(TacticTaxonomy).where(
                TacticTaxonomy.version == request.version,
                TacticTaxonomy.code == request.parent_code,
                TacticTaxonomy.is_active.is_(True),
            )
        )
        if parent is None:
            raise HTTPException(status_code=422, detail={"code": "taxonomy_parent_not_found"})
    row = TacticTaxonomy(
        version=request.version,
        parent_code=request.parent_code,
        code=request.code,
        label=request.label,
        description=request.description,
        is_active=True,
    )
    db.add(row)
    db.flush()
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="tactic_taxonomy_create",
        object_type="tactic_taxonomy",
        object_id=row.id,
        result="success",
        reason="analyst_custom_primary_label",
        after_value={
            "version": row.version,
            "code": row.code,
            "label": row.label,
            "parent_code": row.parent_code,
        },
    )
    db.commit()
    return {
        "id": str(row.id),
        "version": row.version,
        "parent_code": row.parent_code,
        "code": row.code,
        "label": row.label,
        "description": row.description,
        "is_active": row.is_active,
    }


@router.patch("/taxonomies/{taxonomy_id}", response_model=dict)
def update_taxonomy(
    taxonomy_id: UUID,
    request: TacticTaxonomyUpdate,
    db: DbSession,
    actor: AnalystUser,
) -> dict:
    row = db.get(TacticTaxonomy, taxonomy_id)
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "taxonomy_not_found"})
    changes = request.model_dump(exclude_unset=True)
    if "code" in changes:
        duplicate = db.scalar(
            select(TacticTaxonomy).where(
                TacticTaxonomy.version == row.version,
                func.lower(TacticTaxonomy.code) == str(changes["code"]).casefold(),
                TacticTaxonomy.id != row.id,
            )
        )
        if duplicate is not None:
            raise HTTPException(status_code=409, detail={"code": "taxonomy_code_exists"})
    if "label" in changes:
        duplicate = db.scalar(
            select(TacticTaxonomy).where(
                TacticTaxonomy.version == row.version,
                func.lower(TacticTaxonomy.label) == str(changes["label"]).casefold(),
                TacticTaxonomy.id != row.id,
            )
        )
        if duplicate is not None:
            raise HTTPException(status_code=409, detail={"code": "taxonomy_label_exists"})
    before = {field: getattr(row, field) for field in changes}
    for field, value in changes.items():
        setattr(row, field, value)
    if "label" in changes:
        for tactic in db.scalars(
            select(TacticRecord).where(TacticRecord.taxonomy_id == row.id)
        ).all():
            tactic.tactic_type = row.label
            tactic.review_status = "needs_review"
            tactic.reviewer_a_id = None
            tactic.reviewer_b_id = None
            tactic.reviewed_at = None
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="tactic_taxonomy_update",
        object_type="tactic_taxonomy",
        object_id=row.id,
        result="success",
        reason="analyst_edited_primary_label",
        before_value=before,
        after_value=changes,
    )
    db.commit()
    return {
        "id": str(row.id),
        "version": row.version,
        "parent_code": row.parent_code,
        "code": row.code,
        "label": row.label,
        "description": row.description,
        "is_active": row.is_active,
    }


@router.delete("/taxonomies/{taxonomy_id}", response_model=dict)
def delete_taxonomy(
    taxonomy_id: UUID,
    db: DbSession,
    actor: AnalystUser,
) -> dict:
    row = db.get(TacticTaxonomy, taxonomy_id)
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "taxonomy_not_found"})
    usage_count = (
        db.scalar(
            select(func.count())
            .select_from(TacticLabel)
            .where(TacticLabel.taxonomy_id == row.id)
        )
        or 0
    )
    tactic_count = (
        db.scalar(
            select(func.count())
            .select_from(TacticRecord)
            .where(TacticRecord.taxonomy_id == row.id)
        )
        or 0
    )
    action = "deactivated" if usage_count or tactic_count else "deleted"
    if usage_count or tactic_count:
        row.is_active = False
        result_id = row.id
    else:
        result_id = row.id
        db.delete(row)
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="tactic_taxonomy_delete",
        object_type="tactic_taxonomy",
        object_id=result_id,
        result="success",
        reason="analyst_removed_primary_label",
        before_value={"code": row.code, "label": row.label},
        after_value={"action": action, "usage_count": usage_count + tactic_count},
    )
    db.commit()
    return {
        "id": str(result_id),
        "action": action,
        "usage_count": usage_count + tactic_count,
    }


@router.post("", response_model=TacticRead, status_code=status.HTTP_201_CREATED)
def create_tactic(
    request: TacticCreate,
    db: DbSession,
    actor: AnalystUser,
) -> TacticRecord:
    taxonomy = db.scalar(
        select(TacticTaxonomy).where(
            TacticTaxonomy.version == request.taxonomy_version,
            TacticTaxonomy.label == request.tactic_type,
            TacticTaxonomy.is_active.is_(True),
        )
    )
    if taxonomy is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "tactic_type_not_in_controlled_taxonomy"},
        )
    record = TacticRecord(
        team_id=request.team_id,
        match_id=request.match_id,
        round_id=request.round_id,
        map_id=request.map_id,
        side=request.side,
        acting_team_id=request.team_id,
        opponent_team_id=request.opponent_team_id,
        ban_context_json=request.ban_context,
        lineup=sorted({operator.strip() for operator in request.lineup}),
        player_lineup=request.player_lineup,
        sample_count=request.sample_count,
        win_count=request.win_count,
        loss_count=request.loss_count,
        taxonomy_id=taxonomy.id,
        tactic_type=taxonomy.label,
        target_site=request.target_site,
        tempo=request.tempo,
        description=request.description,
        style_epoch=request.style_epoch,
        taxonomy_version=request.taxonomy_version,
        source_snapshot_id=request.source_snapshot_id,
        review_status="needs_review",
        created_by=actor.id,
    )
    db.add(record)
    db.flush()
    db.add(
        TacticLabel(
            tactic_record_id=record.id,
            taxonomy_id=taxonomy.id,
            confidence=1.0,
            reviewed=False,
        )
    )
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="tactic_create",
        object_type="tactic_record",
        object_id=record.id,
        result="success",
        reason="analyst_entry",
        after_value={
            "team_id": str(record.team_id),
            "map_id": record.map_id,
            "lineup": record.lineup,
            "player_lineup": record.player_lineup,
            "sample_count": record.sample_count,
            "win_count": record.win_count,
            "loss_count": record.loss_count,
            "taxonomy_version": record.taxonomy_version,
        },
    )
    db.commit()
    return record


def _split_multi_value(
    value: object,
    *,
    separators: tuple[str, ...] = ("|", ";", "；", "／"),
) -> list[str]:
    text = str(value or "").strip()
    for separator in separators:
        text = text.replace(separator, "\n")
    return [item.strip() for item in text.splitlines() if item.strip()]


def _parse_tactic_file(filename: str, content: bytes) -> list[dict[str, object]]:
    suffix = filename.casefold().rsplit(".", 1)[-1] if "." in filename else ""
    required = {
        "team_short_name",
        "opponent_short_name",
        "map_id",
        "side",
        "lineup",
        "tactic_type",
    }
    if suffix == "csv":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("tactic_csv_must_use_utf8") from exc
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames or not required <= set(reader.fieldnames):
            raise ValueError("tactic_csv_missing_required_columns")
        return [
            dict(row) for row in reader if any(str(value or "").strip() for value in row.values())
        ]
    if suffix == "xlsx":
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = workbook.active
        if sheet is None:
            raise ValueError("tactic_xlsx_has_no_active_sheet")
        values = list(sheet.iter_rows(values_only=True))
        if not values:
            raise ValueError("tactic_xlsx_has_no_rows")
        headers = [str(value or "").strip() for value in values[0]]
        if not required <= set(headers):
            raise ValueError("tactic_xlsx_missing_required_columns")
        return [
            dict(zip(headers, row, strict=False))
            for row in values[1:]
            if any(value is not None and str(value).strip() for value in row)
        ]
    raise ValueError("unsupported_tactic_file_type")


def _resolve_team(db: DbSession, short_name: str) -> Team:
    rows = db.scalars(
        select(Team).where(func.lower(Team.short_name) == short_name.casefold())
    ).all()
    if not rows:
        raise ValueError("tactic_import_team_not_found")
    if len(rows) > 1:
        raise ValueError("tactic_import_team_short_name_ambiguous")
    return rows[0]


def _prepare_tactic_import_row(
    db: DbSession,
    raw: dict[str, object],
) -> TacticCreate:
    team = _resolve_team(db, str(raw.get("team_short_name") or "").strip())
    opponent = _resolve_team(db, str(raw.get("opponent_short_name") or "").strip())
    side_text = str(raw.get("side") or "").strip().casefold()
    side_options: dict[str, Literal["attack", "defense"]] = {
        "attack": "attack",
        "进攻": "attack",
        "defense": "defense",
        "防守": "defense",
    }
    side = side_options.get(side_text)
    if side is None:
        raise ValueError("tactic_import_side_must_be_attack_or_defense")
    taxonomy_version = str(raw.get("taxonomy_version") or "TAX-3.2").strip()
    tactic_type = str(raw.get("tactic_type") or "").strip()
    taxonomy_rows = db.scalars(
        select(TacticTaxonomy).where(
            TacticTaxonomy.version == taxonomy_version,
            TacticTaxonomy.label == tactic_type,
            TacticTaxonomy.is_active.is_(True),
        )
    ).all()
    if len(taxonomy_rows) != 1:
        raise ValueError("tactic_type_not_in_controlled_taxonomy")
    lineup = _split_multi_value(raw.get("lineup"), separators=("|", ";", "；", "／"))
    if len(lineup) != 5 or len({item.casefold() for item in lineup}) != 5:
        raise ValueError("lineup_must_contain_exactly_five_unique_operators")
    return TacticCreate(
        team_id=team.id,
        opponent_team_id=opponent.id,
        map_id=str(raw.get("map_id") or "").strip(),
        side=side,
        lineup=lineup,
        tactic_type=tactic_type,
        target_site=str(raw.get("target_site") or "").strip() or None,
        tempo=str(raw.get("tempo") or "").strip() or None,
        description=str(raw.get("description") or "").strip() or None,
        style_epoch=str(raw.get("style_epoch") or team.default_style_epoch).strip(),
        taxonomy_version=taxonomy_version,
        ban_context=_split_multi_value(raw.get("ban_context")) or ["unknown"],
    )


@router.post("/import/file", response_model=dict)
def import_tactic_file(
    db: DbSession,
    actor: AnalystUser,
    commit: bool = Form(default=False),
    file: UploadFile = File(),
) -> dict:
    filename = file.filename or "tactics-upload.csv"
    content = file.file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail={"code": "file_exceeds_5mb"})
    content_hash = hashlib.sha256(content).hexdigest()
    idempotency_key = f"tactic-file:{content_hash}:{commit}"
    existing = db.scalar(select(IngestJob).where(IngestJob.idempotency_key == idempotency_key))
    if existing is not None:
        details = existing.details_json or {}
        return {
            "job_id": existing.id,
            "status": existing.status,
            "idempotent_replay": True,
            "success_count": existing.success_count,
            "failure_count": existing.failure_count,
            "new_count": details.get("new_count", existing.success_count),
            "update_count": 0,
            "conflict_count": 0,
            "ignored_count": 0,
            "error_count": existing.failure_count,
            "rows": details.get("rows", []),
            "snapshot_id": existing.source_snapshot_id,
            "manual_only": True,
            "liquipedia_configured": False,
        }
    try:
        raw_rows = _parse_tactic_file(filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc
    if not raw_rows:
        raise HTTPException(status_code=422, detail={"code": "tactic_import_has_no_rows"})
    if len(raw_rows) > 500:
        raise HTTPException(status_code=422, detail={"code": "tactic_import_exceeds_500_rows"})

    now = datetime.now(UTC)
    job = IngestJob(
        channel="manual_only",
        job_type="tactic_import",
        idempotency_key=idempotency_key,
        status="queued",
        input_hash=content_hash,
        created_by=actor.id,
        started_at=now,
        details_json={
            "manual_only": True,
            "commit_requested": commit,
            "source_name": filename,
        },
    )
    db.add(job)
    db.flush()

    prepared: list[TacticCreate] = []
    result_rows: list[dict[str, object]] = []
    for index, raw in enumerate(raw_rows):
        try:
            request = _prepare_tactic_import_row(db, raw)
        except ValidationError as exc:
            code = exc.errors()[0].get("msg", "invalid_tactic_row")
            result_rows.append({"index": index, "result": "rejected", "code": code})
            continue
        except ValueError as exc:
            code = str(exc)
            result_rows.append({"index": index, "result": "rejected", "code": code})
            continue
        prepared.append(request)
        result_rows.append(
            {
                "index": index,
                "result": "ready" if not commit else "pending_commit",
                "team_id": str(request.team_id),
                "opponent_team_id": str(request.opponent_team_id),
                "map_id": request.map_id,
                "side": request.side,
                "lineup": request.lineup,
                "tactic_type": request.tactic_type,
                "taxonomy_version": request.taxonomy_version,
            }
        )

    failure_count = sum(row["result"] == "rejected" for row in result_rows)
    snapshot: SourceSnapshot | None = None
    if commit and prepared:
        snapshot = SourceSnapshot(
            source_type="manual",
            source_url=None,
            retrieved_at=now,
            source_revision=f"tactic-import-{job.id}",
            content_hash=content_hash,
            parser_version="tactic-manual-v1",
            as_of_time=now,
            payload_json={
                "manual_only": True,
                "source_name": filename,
                "rows": result_rows,
            },
            status="verified",
            license_status="analyst_attestation",
            published_by=actor.id,
            published_at=now,
            immutable=True,
        )
        db.add(snapshot)
        db.flush()
        for request in prepared:
            taxonomy = db.scalar(
                select(TacticTaxonomy).where(
                    TacticTaxonomy.version == request.taxonomy_version,
                    TacticTaxonomy.label == request.tactic_type,
                    TacticTaxonomy.is_active.is_(True),
                )
            )
            record = TacticRecord(
                team_id=request.team_id,
                map_id=request.map_id,
                side=request.side,
                acting_team_id=request.team_id,
                opponent_team_id=request.opponent_team_id,
                ban_context_json=request.ban_context,
                lineup=sorted({operator.strip() for operator in request.lineup}),
                taxonomy_id=taxonomy.id if taxonomy else None,
                tactic_type=request.tactic_type,
                target_site=request.target_site,
                tempo=request.tempo,
                description=request.description,
                style_epoch=request.style_epoch,
                taxonomy_version=request.taxonomy_version,
                source_snapshot_id=snapshot.id,
                review_status="needs_review",
                created_by=actor.id,
            )
            db.add(record)
            db.flush()
            if taxonomy is not None:
                db.add(
                    TacticLabel(
                        tactic_record_id=record.id,
                        taxonomy_id=taxonomy.id,
                        confidence=1.0,
                        reviewed=False,
                    )
                )
            matching_row = next(
                row
                for row in result_rows
                if row.get("team_id") == str(request.team_id)
                and row.get("map_id") == request.map_id
                and row.get("tactic_type") == request.tactic_type
                and row["result"] == "pending_commit"
            )
            matching_row["result"] = "committed"
            matching_row["tactic_record_id"] = str(record.id)

    success_count = (
        len(prepared) if commit else sum(row["result"] == "ready" for row in result_rows)
    )
    job.status = (
        "failed"
        if prepared == [] and failure_count > 0
        else "partial"
        if failure_count > 0
        else "succeeded"
    )
    job.finished_at = now
    job.success_count = success_count
    job.failure_count = failure_count
    job.source_snapshot_id = snapshot.id if snapshot else None
    job.details_json = {
        **job.details_json,
        "rows": result_rows,
        "new_count": len(prepared),
        "update_count": 0,
        "conflict_count": 0,
        "ignored_count": 0,
        "error_count": failure_count,
        "preview_only": not commit,
    }
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="tactic_import_commit" if commit else "tactic_import_preview",
        object_type="ingest_job",
        object_id=job.id,
        result=job.status,
        reason="manual_only_tactics",
        after_value={
            "success_count": success_count,
            "failure_count": failure_count,
            "snapshot_id": str(snapshot.id) if snapshot else None,
        },
        object_hash=content_hash,
    )
    db.commit()
    return {
        "job_id": job.id,
        "status": job.status,
        "idempotent_replay": False,
        "success_count": success_count,
        "failure_count": failure_count,
        "new_count": len(prepared),
        "update_count": 0,
        "conflict_count": 0,
        "ignored_count": 0,
        "error_count": failure_count,
        "rows": result_rows,
        "snapshot_id": snapshot.id if snapshot else None,
        "manual_only": True,
        "liquipedia_configured": False,
    }


@router.get("/{tactic_id}", response_model=dict)
def get_tactic_detail(tactic_id: UUID, _: CurrentUser, db: DbSession) -> dict:
    record = db.get(TacticRecord, tactic_id)
    if record is None:
        raise HTTPException(status_code=404, detail={"code": "tactic_not_found"})
    evidence = db.scalars(
        select(TacticEvidence)
        .where(TacticEvidence.tactic_record_id == tactic_id)
        .order_by(TacticEvidence.created_at)
    ).all()
    return {
        "record": TacticRead.model_validate(record),
        "evidence": [
            {
                "id": item.id,
                "evidence_type": item.evidence_type,
                "uri": item.uri,
                "timestamp_seconds": item.timestamp_seconds,
                "evidence_hash": item.evidence_hash,
                "transcript": item.transcript,
                "observed_at": item.observed_at,
                "source_snapshot_id": item.source_snapshot_id,
                "review_status": item.review_status,
            }
            for item in evidence
        ],
    }


@router.patch("/{tactic_id}", response_model=TacticRead)
def update_tactic(
    tactic_id: UUID,
    request: TacticUpdate,
    db: DbSession,
    actor: AnalystUser,
) -> TacticRecord:
    record = db.get(TacticRecord, tactic_id)
    if record is None:
        raise HTTPException(status_code=404, detail={"code": "tactic_not_found"})
    changes = request.model_dump(exclude_unset=True)
    if "tactic_type" in changes:
        taxonomy = db.scalar(
            select(TacticTaxonomy).where(
                TacticTaxonomy.version == record.taxonomy_version,
                TacticTaxonomy.label == changes["tactic_type"],
                TacticTaxonomy.is_active.is_(True),
            )
        )
        if taxonomy is None:
            raise HTTPException(
                status_code=422,
                detail={"code": "tactic_type_not_in_controlled_taxonomy"},
            )
        record.taxonomy_id = taxonomy.id
        existing_label = db.scalar(
            select(TacticLabel).where(
                TacticLabel.tactic_record_id == record.id,
                TacticLabel.taxonomy_id == taxonomy.id,
            )
        )
        if existing_label is None:
            db.add(
                TacticLabel(
                    tactic_record_id=record.id,
                    taxonomy_id=taxonomy.id,
                    confidence=1.0,
                    reviewed=False,
                )
            )
    if "lineup" in changes:
        changes["lineup"] = sorted(set(changes["lineup"]))
    if "player_lineup" in changes:
        changes["player_lineup"] = (
            sorted(set(changes["player_lineup"]))
            if changes["player_lineup"] is not None
            else None
        )
    if "ban_context" in changes:
        changes["ban_context_json"] = changes.pop("ban_context")
    before = {field: getattr(record, field) for field in changes}
    for field, value in changes.items():
        setattr(record, field, value)
    record.review_status = "needs_review"
    record.reviewer_a_id = None
    record.reviewer_b_id = None
    record.reviewed_at = None
    for label in db.scalars(
        select(TacticLabel).where(TacticLabel.tactic_record_id == record.id)
    ).all():
        label.reviewed = False
        label.reviewer_a_id = None
        label.reviewer_b_id = None
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="tactic_update",
        object_type="tactic_record",
        object_id=record.id,
        result="success",
        reason="analyst_correction_resets_review",
        before_value=before,
        after_value=changes,
    )
    db.commit()
    return record


@router.post(
    "/{tactic_id}/evidence",
    response_model=TacticEvidenceRead,
    status_code=status.HTTP_201_CREATED,
)
def add_tactic_evidence(
    tactic_id: UUID,
    request: TacticEvidenceCreate,
    db: DbSession,
    actor: AnalystUser,
) -> TacticEvidence:
    record = db.get(TacticRecord, tactic_id)
    if record is None:
        raise HTTPException(status_code=404, detail={"code": "tactic_not_found"})
    evidence_hash = request.evidence_hash or stable_hash(
        {
            "uri": request.uri,
            "timestamp_seconds": request.timestamp_seconds,
            "transcript": request.transcript,
        }
    )
    evidence = TacticEvidence(
        tactic_record_id=record.id,
        evidence_type=request.evidence_type,
        uri=request.uri,
        timestamp_seconds=request.timestamp_seconds,
        evidence_hash=evidence_hash,
        transcript=request.transcript,
        observed_at=request.observed_at or datetime.now(UTC),
        source_snapshot_id=record.source_snapshot_id,
        review_status="needs_review",
    )
    db.add(evidence)
    record.review_status = "needs_review"
    record.reviewer_a_id = None
    record.reviewer_b_id = None
    record.reviewed_at = None
    db.flush()
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="tactic_evidence_add",
        object_type="tactic_evidence",
        object_id=evidence.id,
        result="success",
        reason="analyst_evidence_attachment",
        after_value={
            "tactic_record_id": str(record.id),
            "evidence_type": evidence.evidence_type,
            "timestamp_seconds": evidence.timestamp_seconds,
        },
        object_hash=evidence_hash,
    )
    db.commit()
    return evidence


@router.get("/evidence/search", response_model=list[dict])
def search_tactic_evidence(
    _: CurrentUser,
    db: DbSession,
    team_id: UUID | None = Query(default=None),
    map_id: str | None = Query(default=None),
    query: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[dict]:
    statement = (
        select(TacticEvidence, TacticRecord)
        .join(TacticRecord, TacticRecord.id == TacticEvidence.tactic_record_id)
        .where(TacticEvidence.review_status == "verified")
        .order_by(TacticEvidence.observed_at.desc())
        .limit(limit)
    )
    if team_id:
        statement = statement.where(TacticRecord.team_id == team_id)
    if map_id:
        statement = statement.where(TacticRecord.map_id == map_id)
    if query:
        pattern = f"%{query.strip()}%"
        statement = statement.where(
            TacticRecord.tactic_type.ilike(pattern)
            | TacticRecord.description.ilike(pattern)
            | TacticEvidence.transcript.ilike(pattern)
        )
    rows = db.execute(statement).all()
    return [
        {
            "evidence": {
                "id": str(evidence.id),
                "evidence_type": evidence.evidence_type,
                "uri": evidence.uri,
                "timestamp_seconds": evidence.timestamp_seconds,
                "evidence_hash": evidence.evidence_hash,
                "transcript": evidence.transcript,
                "observed_at": evidence.observed_at,
                "review_status": evidence.review_status,
            },
            "tactic": {
                "id": str(tactic.id),
                "team_id": str(tactic.team_id),
                "map_id": tactic.map_id,
                "side": tactic.side,
                "tactic_type": tactic.tactic_type,
                "target_site": tactic.target_site,
                "tempo": tactic.tempo,
                "lineup": tactic.lineup,
                "review_status": tactic.review_status,
            },
        }
        for evidence, tactic in rows
    ]


@router.post("/{tactic_id}/review", response_model=TacticRead)
def review_tactic(
    tactic_id: UUID,
    request: TacticReviewRequest,
    db: DbSession,
    actor: AnalystUser,
) -> TacticRecord:
    record = db.get(TacticRecord, tactic_id)
    if record is None:
        raise HTTPException(status_code=404, detail={"code": "tactic_not_found"})
    if record.review_status == "verified":
        raise HTTPException(status_code=409, detail={"code": "tactic_already_verified"})
    evidence_rows = db.scalars(
        select(TacticEvidence).where(TacticEvidence.tactic_record_id == record.id)
    ).all()
    label_rows = db.scalars(
        select(TacticLabel).where(TacticLabel.tactic_record_id == record.id)
    ).all()
    if not evidence_rows:
        raise HTTPException(status_code=409, detail={"code": "tactic_evidence_required"})
    if request.decision == "rejected":
        record.review_status = "rejected"
        for evidence in evidence_rows:
            evidence.review_status = "rejected"
            evidence.reviewed_by = actor.id
    elif record.reviewer_a_id is None:
        record.reviewer_a_id = actor.id
        record.review_status = "needs_review"
        for label in label_rows:
            label.reviewer_a_id = actor.id
    else:
        if record.reviewer_a_id == actor.id:
            raise HTTPException(
                status_code=409,
                detail={"code": "second_reviewer_must_differ_from_first_reviewer"},
            )
        record.reviewer_b_id = actor.id
        record.review_status = "verified"
        record.reviewed_at = datetime.now(UTC)
        for evidence in evidence_rows:
            evidence.review_status = "verified"
            evidence.reviewed_by = actor.id
        for label in label_rows:
            label.reviewed = True
            label.reviewer_b_id = actor.id
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="tactic_review",
        object_type="tactic_record",
        object_id=record.id,
        result="success",
        reason=request.reason,
        after_value={"review_status": record.review_status},
    )
    db.commit()
    return record

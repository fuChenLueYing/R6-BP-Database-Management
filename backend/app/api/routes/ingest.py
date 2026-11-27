import asyncio
import json
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.database import SessionLocal
from app.deps import AnalystUser, CurrentUser, DbSession
from app.models import IngestJob
from app.schemas import IngestJobCreate, IngestJobRead
from app.services.audit import append_audit_event
from app.utils import stable_hash

router = APIRouter(prefix="/api/v1/ingest", tags=["任务状态"])
TERMINAL_STATUSES = {"succeeded", "partial", "failed", "dead_letter"}


@router.post("/jobs", response_model=IngestJobRead, status_code=201)
def create_ingest_job(
    request: IngestJobCreate,
    db: DbSession,
    actor: AnalystUser,
) -> IngestJob:
    key = request.idempotency_key or (
        "manual-refresh:"
        + stable_hash(
            {
                "job_type": request.job_type,
                "snapshot": request.source_snapshot_id,
                "details": request.details,
            }
        )
    )
    existing = db.scalar(select(IngestJob).where(IngestJob.idempotency_key == key))
    if existing is not None:
        return existing
    now = datetime.now(UTC)
    job = IngestJob(
        channel="manual_only",
        job_type=request.job_type,
        idempotency_key=key,
        status="succeeded",
        input_hash=stable_hash(request.model_dump(mode="json")),
        source_snapshot_id=request.source_snapshot_id,
        created_by=actor.id,
        started_at=now,
        finished_at=now,
        success_count=0,
        failure_count=0,
        details_json={
            **request.details,
            "manual_only": True,
            "reason": request.reason,
            "external_calls": 0,
        },
    )
    db.add(job)
    db.flush()
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="ingest_job_create",
        object_type="ingest_job",
        object_id=job.id,
        result="success",
        reason=request.reason,
        after_value={"job_type": request.job_type, "channel": "manual_only"},
        object_hash=job.input_hash,
    )
    db.commit()
    return job


@router.get("/jobs", response_model=list[IngestJobRead])
def list_ingest_jobs(
    _: CurrentUser,
    db: DbSession,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[IngestJob]:
    statement = select(IngestJob).order_by(IngestJob.created_at.desc()).limit(limit)
    if status_filter:
        statement = statement.where(IngestJob.status == status_filter)
    return list(db.scalars(statement).all())


@router.get("/jobs/{job_id}", response_model=IngestJobRead)
def get_ingest_job(job_id: UUID, _: CurrentUser, db: DbSession) -> IngestJob:
    job = db.get(IngestJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "ingest_job_not_found"})
    return job


@router.get("/jobs/{job_id}/events")
async def ingest_job_events(job_id: UUID, _: CurrentUser) -> StreamingResponse:
    async def event_stream():
        for _attempt in range(60):
            with SessionLocal() as db:
                job = db.get(IngestJob, job_id)
                if job is None:
                    payload = {"job_id": str(job_id), "status": "not_found"}
                    yield f"event: error\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                    return
                payload = {
                    "job_id": str(job.id),
                    "status": job.status,
                    "success_count": job.success_count,
                    "failure_count": job.failure_count,
                    "source_snapshot_id": str(job.source_snapshot_id)
                    if job.source_snapshot_id
                    else None,
                    "error_message": job.error_message,
                }
                yield f"event: status\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                if job.status in TERMINAL_STATUSES:
                    return
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

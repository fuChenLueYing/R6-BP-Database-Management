from fastapi import APIRouter
from sqlalchemy import select

from app.deps import CurrentUser, DbSession
from app.models import AuditEvent
from app.schemas import AuditRead

router = APIRouter(prefix="/api/v1/audit", tags=["审计"])


@router.get("", response_model=list[AuditRead])
def list_audit_events(
    _: CurrentUser,
    db: DbSession,
    limit: int = 100,
) -> list[AuditEvent]:
    limit = min(max(limit, 1), 500)
    return list(
        db.scalars(select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(limit)).all()
    )

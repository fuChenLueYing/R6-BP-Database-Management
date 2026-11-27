from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.system import AuditEvent, User


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (UUID, datetime, Path, Enum)):
        return str(value)
    return value


def append_audit_event(
    db: Session,
    *,
    actor: User | None,
    actor_name: str,
    actor_role: str,
    action: str,
    object_type: str,
    object_id: str | UUID | None,
    result: str,
    reason: str,
    before_value: dict[str, Any] | None = None,
    after_value: dict[str, Any] | None = None,
    object_hash: str | None = None,
    request_id: str | None = None,
) -> AuditEvent:
    event = AuditEvent(
        actor_id=actor.id if actor else None,
        actor_name=actor_name,
        actor_role=actor_role,
        action=action,
        object_type=object_type,
        object_id=str(object_id) if object_id else None,
        result=result,
        reason=reason,
        before_value=_json_safe(before_value),
        after_value=_json_safe(after_value),
        object_hash=object_hash,
        request_id=request_id,
    )
    db.add(event)
    db.flush()
    return event

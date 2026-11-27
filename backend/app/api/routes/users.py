from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import or_, select

from app.deps import AdminUser, AnalystUser, CurrentUser, DbSession
from app.models import User
from app.schemas import (
    AnalystCreateRequest,
    UserInviteRequest,
    UserRead,
    UserRevokeRequest,
)
from app.security import hash_password
from app.services.audit import append_audit_event

router = APIRouter(prefix="/api/v1/users", tags=["用户管理"])


@router.get("", response_model=list[UserRead])
def list_users(current_user: CurrentUser, db: DbSession) -> list[User]:
    if current_user.role == "guest":
        return [current_user]
    return list(db.scalars(select(User).order_by(User.created_at)).all())


@router.post("/invite", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def invite_guest(
    request: UserInviteRequest,
    db: DbSession,
    actor: AnalystUser,
) -> User:
    existing = db.scalar(
        select(User).where(or_(User.username == request.username, User.email == request.email))
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail={"code": "username_or_email_exists"})
    user = User(
        username=request.username,
        email=request.email,
        display_name=request.display_name,
        role="guest",
        password_hash=hash_password(request.temporary_password),
        is_active=True,
    )
    db.add(user)
    db.flush()
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="guest_invite",
        object_type="user",
        object_id=user.id,
        result="success",
        reason="analyst_created_read_only_guest",
        after_value={
            "username": user.username,
            "email": user.email,
            "role": user.role,
        },
    )
    db.commit()
    return user


@router.post("/analysts", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_analyst(
    request: AnalystCreateRequest,
    db: DbSession,
    actor: AdminUser,
) -> User:
    existing = db.scalar(
        select(User).where(or_(User.username == request.username, User.email == request.email))
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail={"code": "username_or_email_exists"})
    user = User(
        username=request.username,
        email=request.email,
        display_name=request.display_name,
        role="analyst",
        password_hash=hash_password(request.temporary_password),
        is_active=True,
    )
    db.add(user)
    db.flush()
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="analyst_create",
        object_type="user",
        object_id=user.id,
        result="success",
        reason="admin_created_analyst",
        after_value={
            "username": user.username,
            "email": user.email,
            "role": user.role,
        },
    )
    db.commit()
    return user


@router.post("/{user_id}/deactivate", response_model=UserRead)
def deactivate_user(
    user_id: UUID,
    db: DbSession,
    actor: AnalystUser,
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail={"code": "user_not_found"})
    if user.username == "root" or user.role == "admin":
        raise HTTPException(
            status_code=409,
            detail={"code": "root_or_admin_account_is_protected"},
        )
    if user.id == actor.id:
        raise HTTPException(status_code=409, detail={"code": "cannot_deactivate_self"})
    if actor.role != "admin" and user.role != "guest":
        raise HTTPException(
            status_code=403,
            detail={"code": "admin_role_required_for_analyst_management"},
        )
    if user.revoked_at is not None:
        raise HTTPException(status_code=409, detail={"code": "user_is_revoked"})
    if not user.is_active:
        raise HTTPException(status_code=409, detail={"code": "user_already_inactive"})
    before = {"is_active": user.is_active}
    user.is_active = False
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action=f"{user.role}_deactivate",
        object_type="user",
        object_id=user.id,
        result="success",
        reason=f"{actor.role}_deactivated_{user.role}",
        before_value=before,
        after_value={"is_active": False},
    )
    db.commit()
    return user


@router.post("/{user_id}/reactivate", response_model=UserRead)
def reactivate_user(
    user_id: UUID,
    db: DbSession,
    actor: AdminUser,
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail={"code": "user_not_found"})
    if user.username == "root" or user.role == "admin":
        raise HTTPException(
            status_code=409,
            detail={"code": "root_or_admin_account_is_protected"},
        )
    if user.revoked_at is not None:
        raise HTTPException(status_code=409, detail={"code": "revoked_user_cannot_be_reactivated"})
    before = {"is_active": user.is_active}
    user.is_active = True
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action=f"{user.role}_reactivate",
        object_type="user",
        object_id=user.id,
        result="success",
        reason="admin_reactivated_user",
        before_value=before,
        after_value={"is_active": True},
    )
    db.commit()
    return user


@router.post("/{user_id}/revoke", response_model=UserRead)
def revoke_user(
    user_id: UUID,
    request: UserRevokeRequest,
    db: DbSession,
    actor: AdminUser,
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail={"code": "user_not_found"})
    if user.username == "root" or user.role == "admin":
        raise HTTPException(
            status_code=409,
            detail={"code": "root_or_admin_account_is_protected"},
        )
    if user.id == actor.id:
        raise HTTPException(status_code=409, detail={"code": "cannot_revoke_self"})
    now = datetime.now(UTC)
    before = {
        "is_active": user.is_active,
        "revoked_at": user.revoked_at.isoformat() if user.revoked_at else None,
    }
    user.is_active = False
    user.revoked_at = now
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action=f"{user.role}_revoke",
        object_type="user",
        object_id=user.id,
        result="success",
        reason=request.reason,
        before_value=before,
        after_value={
            "is_active": False,
            "revoked_at": now.isoformat(),
        },
    )
    db.commit()
    return user

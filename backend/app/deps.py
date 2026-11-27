from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import UserRole
from app.models.system import User
from app.security import decode_access_token, user_id_from_claims
from app.services.audit import append_audit_event

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token")
type DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: DbSession,
    token: Annotated[str, Depends(oauth2_scheme)],
) -> User:
    claims = decode_access_token(token)
    user = db.scalar(select(User).where(User.id == user_id_from_claims(claims)))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "inactive_user", "message": "身份已停用"},
        )
    return user


type CurrentUser = Annotated[User, Depends(get_current_user)]


def require_analyst(db: DbSession, current_user: CurrentUser) -> User:
    if current_user.role not in {UserRole.ANALYST, UserRole.ADMIN}:
        append_audit_event(
            db,
            actor=current_user,
            actor_name=current_user.display_name,
            actor_role=current_user.role,
            action="write_request",
            object_type="permission_guard",
            object_id=None,
            result="denied",
            reason="guest_write_forbidden",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "guest_write_forbidden", "message": "游客身份只读"},
        )
    return current_user


type AnalystUser = Annotated[User, Depends(require_analyst)]


def require_admin(db: DbSession, current_user: CurrentUser) -> User:
    if current_user.role != UserRole.ADMIN:
        guest_denied = current_user.role == UserRole.GUEST
        append_audit_event(
            db,
            actor=current_user,
            actor_name=current_user.display_name,
            actor_role=current_user.role,
            action="admin_request",
            object_type="permission_guard",
            object_id=None,
            result="denied",
            reason="guest_write_forbidden" if guest_denied else "admin_role_required",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "guest_write_forbidden" if guest_denied else "admin_role_required",
                "message": "游客身份只读" if guest_denied else "仅管理员可执行",
            },
        )
    return current_user


type AdminUser = Annotated[User, Depends(require_admin)]

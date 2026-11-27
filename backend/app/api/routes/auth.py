from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select, update

from app.deps import CurrentUser, DbSession
from app.models import User
from app.schemas import TokenRequest, TokenResponse, UserRead
from app.security import create_access_token, hash_password, verify_password
from app.services.audit import append_audit_event

router = APIRouter(prefix="/api/v1/auth", tags=["身份"])


def _authenticate(db: DbSession, username: str, password: str) -> TokenResponse:
    user = db.scalar(select(User).where(User.username == username))
    if user is None or not user.is_active or user.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_credentials", "message": "账号或密码错误"},
        )
    first_root_password_binding = False
    if user.username == "root" and user.password_setup_required:
        new_hash = hash_password(password)
        result = db.execute(
            update(User)
            .where(
                User.id == user.id,
                User.password_setup_required.is_(True),
                User.is_active.is_(True),
                User.revoked_at.is_(None),
            )
            .values(
                password_hash=new_hash,
                password_setup_required=False,
            )
        )
        db.refresh(user)
        bound_rows = int(getattr(result, "rowcount", 0) or 0)
        if bound_rows == 1:
            first_root_password_binding = True
        elif not verify_password(password, user.password_hash):
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "invalid_credentials", "message": "账号或密码错误"},
            )
    elif not verify_password(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_credentials", "message": "账号或密码错误"},
        )
    user.last_login_at = datetime.now(UTC)
    token, expires_at = create_access_token(user)
    append_audit_event(
        db,
        actor=user,
        actor_name=user.display_name,
        actor_role=user.role,
        action="login",
        object_type="session",
        object_id=user.id,
        result="success",
        reason=(
            "first_use_root_password_bound"
            if first_root_password_binding
            else "password_login"
        ),
    )
    db.commit()
    return TokenResponse(
        access_token=token,
        expires_at=expires_at,
        user=UserRead.model_validate(user),
    )


@router.post("/token", response_model=TokenResponse)
def token_form(
    db: DbSession,
    form: OAuth2PasswordRequestForm = Depends(),
) -> TokenResponse:
    return _authenticate(db, form.username, form.password)


@router.post("/login", response_model=TokenResponse)
def token_json(db: DbSession, request: TokenRequest) -> TokenResponse:
    return _authenticate(db, request.username, request.password)


@router.get("/me", response_model=UserRead)
def me(current_user: CurrentUser) -> User:
    return current_user

from sqlalchemy import select

from app.database import SessionLocal
from app.models import User
from app.security import hash_password

UAT_USERS = (
    ("llj", "llj", "UatLlj!2026"),
    ("nado", "nado", "UatNado!2026"),
)


def main() -> None:
    with SessionLocal() as db:
        for username, display_name, password in UAT_USERS:
            user = db.scalar(select(User).where(User.username == username))
            if user is None:
                user = User(
                    username=username,
                    display_name=display_name,
                    role="analyst",
                    password_hash=hash_password(password),
                    is_active=True,
                )
                db.add(user)
            else:
                user.display_name = display_name
                user.role = "analyst"
                user.password_hash = hash_password(password)
                user.is_active = True
        db.commit()


if __name__ == "__main__":
    main()

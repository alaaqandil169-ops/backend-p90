"""FastAPI dependencies: DB session, current user, role checks. IDs always come from the JWT."""
from fastapi import Depends, Header
from sqlalchemy.orm import Session

from .database import get_db
from .errors import ApiError
from .models import Provider, User
from .security import decode_access_token


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def _user_from_token(db: Session, token: str | None) -> User | None:
    claims = decode_access_token(token) if token else None
    if not claims or not str(claims.get("sub", "")).isdigit():
        return None
    return db.get(User, int(claims["sub"]))


def get_optional_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User | None:
    return _user_from_token(db, _bearer(authorization))


def get_current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User:
    user = _user_from_token(db, _bearer(authorization))
    if user is None:
        raise ApiError(401, "UNAUTHORIZED", "Not authenticated")
    return user


def require_roles(*roles: str):
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise ApiError(403, "FORBIDDEN", "Not enough permissions")
        return user

    return checker


def get_provider_of(db: Session, user: User) -> Provider:
    provider = user.provider
    if provider is None:  # a Provider-role user without a Providers row = broken data
        raise ApiError(403, "FORBIDDEN", "Provider profile not found")
    return provider

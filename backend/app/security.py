"""Password hashing (bcrypt), JWT, and a tiny in-memory login rate limiter."""
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from .config import settings
from .errors import ApiError
from .models import User

_DUMMY_HASH = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt()).decode()


def password_too_long(password: str) -> bool:
    return len(password.encode("utf-8")) > 72  # bcrypt limit


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str | None) -> bool:
    """Always runs one bcrypt check (even for unknown emails) so timing doesn't reveal if an email exists."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), (password_hash or _DUMMY_HASH).encode()) and password_hash is not None
    except ValueError:
        return False


def create_access_token(user: User) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_MINUTES)
    claims = {"sub": str(user.id), "role": user.role, "name": user.full_name, "exp": expires}
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None


# ---- login rate limit: 10 failed attempts / 15 minutes per (ip, email) ----
_WINDOW_SECONDS, _MAX_FAILURES = 15 * 60, 10
_failures: dict[str, list[float]] = defaultdict(list)


def _recent(key: str) -> list[float]:
    cutoff = time.time() - _WINDOW_SECONDS
    _failures[key] = [t for t in _failures[key] if t > cutoff]
    return _failures[key]


def check_login_allowed(key: str) -> None:
    if len(_recent(key)) >= _MAX_FAILURES:
        raise ApiError(429, "TOO_MANY_REQUESTS", "Too many failed attempts. Try again later.")


def record_login_failure(key: str) -> None:
    _recent(key).append(time.time())


def clear_login_failures(key: str) -> None:
    _failures.pop(key, None)


def reset_rate_limits() -> None:  # used by tests
    _failures.clear()

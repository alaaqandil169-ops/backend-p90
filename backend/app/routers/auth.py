import re

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..errors import ApiError, field_error
from ..models import ROLE_PROVIDER, ROLE_STUDENT, Provider, StudentProfile, User
from ..schemas import LoginIn, RegisterIn
from ..security import (
    check_login_allowed,
    clear_login_failures,
    create_access_token,
    hash_password,
    password_too_long,
    record_login_failure,
    verify_password,
)
from ..serializers import user_public

router = APIRouter(prefix="/auth", tags=["auth"])

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _strong(password: str) -> bool:
    return len(password) >= 8 and any(c.isupper() for c in password) and any(c.islower() for c in password) and any(c.isdigit() for c in password)


@router.post("/register", status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if body.role not in (ROLE_STUDENT, ROLE_PROVIDER):  # Admin accounts are seeded, never registered
        raise ApiError(403, "FORBIDDEN", "Role not allowed")
    email = body.email.strip().lower()
    if not _EMAIL.match(email):
        raise field_error("email", "Invalid email address")
    if db.scalar(select(User.id).where(User.email == email)):
        raise ApiError(409, "EMAIL_EXISTS", "Email already registered")
    if not _strong(body.password) or password_too_long(body.password):
        raise ApiError(422, "WEAK_PASSWORD", "Password must be 8-72 bytes with upper, lower and a digit")
    if body.role == ROLE_PROVIDER:
        if not body.organization_name:
            raise field_error("organization_name", "Field required")
        if not body.country:
            raise field_error("country", "Field required")

    user = User(full_name=body.full_name, email=email, password_hash=hash_password(body.password), role=body.role)
    db.add(user)
    try:
        db.flush()
        if user.role == ROLE_STUDENT:
            db.add(StudentProfile(user_id=user.id, skills=[], extracted_cv_text=""))
        else:
            db.add(
                Provider(
                    user_id=user.id, organization_name=body.organization_name, country=body.country,
                    official_website=body.official_website or "", is_verified=False,
                )
            )
        db.commit()
    except IntegrityError:  # two simultaneous registrations with the same email
        db.rollback()
        raise ApiError(409, "EMAIL_EXISTS", "Email already registered")
    db.refresh(user)
    return user_public(user)


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    key = f"{request.client.host if request.client else '-'}|{email}"
    check_login_allowed(key)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(body.password, user.password_hash if user else None):
        record_login_failure(key)
        raise ApiError(401, "INVALID_CREDENTIALS", "Incorrect email or password")
    clear_login_failures(key)
    return {"access_token": create_access_token(user), "token_type": "bearer", "user": user_public(user)}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return user_public(user)

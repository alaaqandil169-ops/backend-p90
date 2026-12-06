from collections import Counter
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import require_roles
from ..errors import ApiError, field_error
from ..models import (
    REVIEW_APPROVED,
    REVIEW_PENDING,
    REVIEW_REJECTED,
    ROLE_ADMIN,
    ROLE_STUDENT,
    Application,
    Provider,
    Scholarship,
    User,
    utcnow,
)
from ..schemas import ReviewIn, VerifyIn
from ..serializers import iso, serialize_scholarships

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_roles(ROLE_ADMIN))])


def _last_months(n: int = 6) -> list[str]:
    now, months = utcnow(), []
    year, month = now.year, now.month
    for _ in range(n):
        months.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return months[::-1]  # oldest → newest


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    count = lambda stmt: db.scalar(select(func.count()).select_from(stmt.subquery())) or 0  # noqa: E731
    applied = db.execute(select(Application.applied_at, Application.ai_match_score)).all()
    per_month = Counter(a.strftime("%Y-%m") for a, _ in applied)
    scores = [s for _, s in applied if s is not None]
    return {
        "students_count": count(select(User.id).where(User.role == ROLE_STUDENT)),
        "providers_count": count(select(Provider.id)),
        "verified_providers_count": count(select(Provider.id).where(Provider.is_verified.is_(True))),
        "pending_providers_count": count(select(Provider.id).where(Provider.is_verified.is_(False))),
        "scholarships_count": count(
            select(Scholarship.id).where(Scholarship.is_active.is_(True), Scholarship.is_deleted.is_(False), Scholarship.review_status == REVIEW_APPROVED)
        ),
        "pending_scholarships_count": count(
            select(Scholarship.id).where(Scholarship.review_status == REVIEW_PENDING, Scholarship.is_deleted.is_(False))
        ),
        "applications_count": len(applied),
        "monthly_applications": [{"month": m, "count": per_month.get(m, 0)} for m in _last_months()],
        "match_distribution": {
            "high": sum(1 for s in scores if s >= settings.MATCH_HIGH),
            "medium": sum(1 for s in scores if settings.MATCH_MEDIUM <= s < settings.MATCH_HIGH),
            "low": sum(1 for s in scores if s < settings.MATCH_MEDIUM),
        },
    }


def _provider_out(p: Provider, scholarships_count: int) -> dict:
    return {
        "id": p.id, "user_id": p.user_id, "organization_name": p.organization_name, "country": p.country,
        "official_website": p.official_website, "is_verified": p.is_verified, "email": p.user.email,
        "created_at": iso(p.user.created_at), "scholarships_count": scholarships_count,
    }


@router.get("/providers")
def providers(verified: bool | None = None, db: Session = Depends(get_db)):
    stmt = select(Provider).join(User, User.id == Provider.user_id).order_by(User.created_at.desc())
    if verified is not None:
        stmt = stmt.where(Provider.is_verified.is_(verified))
    rows = db.scalars(stmt).all()
    counts = dict(
        db.execute(select(Scholarship.provider_id, func.count()).where(Scholarship.is_deleted.is_(False)).group_by(Scholarship.provider_id)).all()
    )
    items = [_provider_out(p, counts.get(p.id, 0)) for p in rows]
    return {"items": items, "total": len(items)}


@router.patch("/providers/{provider_id}/verify")
def verify_provider(provider_id: int, body: VerifyIn, db: Session = Depends(get_db)):
    provider = db.get(Provider, provider_id)
    if provider is None:
        raise ApiError(404, "NOT_FOUND", "Provider not found")
    provider.is_verified = body.is_verified
    db.commit()
    count = db.scalar(select(func.count()).select_from(Scholarship).where(Scholarship.provider_id == provider.id, Scholarship.is_deleted.is_(False)))
    return _provider_out(provider, count or 0)


@router.get("/scholarships")
def admin_scholarships(review: str | None = Query(default=None), admin: User = Depends(require_roles(ROLE_ADMIN)), db: Session = Depends(get_db)):
    if review is not None and review not in (REVIEW_PENDING, REVIEW_APPROVED, REVIEW_REJECTED):
        raise field_error("review", "Invalid review status", where="query")
    stmt = select(Scholarship).where(Scholarship.is_deleted.is_(False)).order_by(Scholarship.created_at.desc())
    if review:
        stmt = stmt.where(Scholarship.review_status == review)
    items = serialize_scholarships(db, list(db.scalars(stmt)), admin)
    return {"items": items, "total": len(items)}


@router.patch("/scholarships/{scholarship_id}/review")
def review_scholarship(scholarship_id: int, body: ReviewIn, admin: User = Depends(require_roles(ROLE_ADMIN)), db: Session = Depends(get_db)):
    s = db.get(Scholarship, scholarship_id)
    if s is None or s.is_deleted:
        raise ApiError(404, "NOT_FOUND", "Scholarship not found")
    s.review_status = body.review_status
    db.commit()
    return serialize_scholarships(db, [s], admin)[0]

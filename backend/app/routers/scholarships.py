from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_optional_user, get_provider_of, require_roles
from ..errors import ApiError, field_error
from ..models import (
    REVIEW_APPROVED,
    REVIEW_PENDING,
    ROLE_ADMIN,
    ROLE_PROVIDER,
    ROLE_STUDENT,
    STATUS_PENDING,
    APPLICATION_STATUSES,
    Application,
    Provider,
    Scholarship,
    StudentProfile,
    User,
    utcnow,
)
from ..schemas import ScholarshipCreate, ScholarshipPatch
from ..serializers import iso, serialize_scholarships
from ..services.matching import index_scholarship

router = APIRouter(prefix="/scholarships", tags=["scholarships"])


# ----------------------------------------------------------------- helpers shared with other routers
def public_conditions():
    """What the public catalogue shows: active + approved + not soft-deleted."""
    return (Scholarship.is_active.is_(True), Scholarship.is_deleted.is_(False), Scholarship.review_status == REVIEW_APPROVED)


def clamp_page(page: int, page_size: int) -> tuple[int, int]:
    return max(1, page or 1), min(50, max(1, page_size or 9))


def paginate(rows: list, page: int, page_size: int) -> dict:
    start = (page - 1) * page_size
    return {"items": rows[start : start + page_size], "total": len(rows), "page": page, "page_size": page_size}


def get_owned_scholarship(db: Session, user: User, scholarship_id: int) -> Scholarship:
    s = db.get(Scholarship, scholarship_id)
    if s is None or s.is_deleted:
        raise ApiError(404, "NOT_FOUND", "Scholarship not found")
    if s.provider_id != get_provider_of(db, user).id:
        raise ApiError(403, "FORBIDDEN", "You do not own this scholarship")
    return s


# ----------------------------------------------------------------- public
@router.get("")
def list_scholarships(
    q: str | None = None,
    country: str | None = None,
    degree: list[str] = Query(default=[]),
    funding: list[str] = Query(default=[]),
    major: str | None = None,
    sort: Literal["newest", "deadline", "match"] = "newest",
    page: int = 1,
    page_size: int = 9,
    viewer: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    page, page_size = clamp_page(page, page_size)
    stmt = select(Scholarship).join(Provider, Provider.id == Scholarship.provider_id).where(*public_conditions())
    if q and q.strip():
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(
            or_(
                Scholarship.title.ilike(like, escape="\\"),
                Scholarship.description.ilike(like, escape="\\"),
                Provider.organization_name.ilike(like, escape="\\"),
            )
        )
    if country:
        stmt = stmt.where(Scholarship.country == country)
    if degree:
        stmt = stmt.where(Scholarship.target_degree.in_(degree))
    if funding:
        stmt = stmt.where(Scholarship.funding_type.in_(funding))
    if major:
        stmt = stmt.where(or_(Scholarship.required_major == major, Scholarship.required_major == "Any"))

    is_student = viewer is not None and viewer.role == ROLE_STUDENT
    if sort == "match" and is_student:  # needs the computed score → sort in Python
        rows = serialize_scholarships(db, list(db.scalars(stmt)), viewer)
        rows.sort(key=lambda r: r["match"]["match_score"] if r["match"]["match_score"] is not None else -1, reverse=True)
        return paginate(rows, page, page_size)

    stmt = stmt.order_by(Scholarship.deadline.asc() if sort == "deadline" else Scholarship.created_at.desc(), Scholarship.id.desc())
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    page_items = db.scalars(stmt.limit(page_size).offset((page - 1) * page_size)).all()
    return {"items": serialize_scholarships(db, list(page_items), viewer), "total": total, "page": page, "page_size": page_size}


@router.get("/{scholarship_id}")
def get_scholarship(scholarship_id: int, viewer: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    s = db.get(Scholarship, scholarship_id)
    if s is None or s.is_deleted:
        raise ApiError(404, "NOT_FOUND", "Scholarship not found")
    is_public = s.is_active and s.review_status == REVIEW_APPROVED
    is_owner = viewer is not None and viewer.role == ROLE_PROVIDER and viewer.provider is not None and viewer.provider.id == s.provider_id
    if not is_public and not (is_owner or (viewer is not None and viewer.role == ROLE_ADMIN)):
        raise ApiError(404, "NOT_FOUND", "Scholarship not found")  # hidden ones look non-existent
    return serialize_scholarships(db, [s], viewer)[0]


# ----------------------------------------------------------------- provider
@router.post("", status_code=201)
def create_scholarship(body: ScholarshipCreate, user: User = Depends(require_roles(ROLE_PROVIDER)), db: Session = Depends(get_db)):
    provider = get_provider_of(db, user)
    if not provider.is_verified:
        raise ApiError(403, "PROVIDER_NOT_VERIFIED", "Provider is not verified yet")
    if body.deadline <= utcnow():
        raise field_error("deadline", "Deadline must be in the future")
    s = Scholarship(
        provider_id=provider.id,
        title=body.title,
        description=(body.description or "").strip(),
        country=body.country,
        target_degree=body.target_degree,
        required_major=body.required_major,
        min_gpa=body.min_gpa,
        funding_type=body.funding_type,
        funding_percentage=100 if body.funding_type == "Full" else body.funding_percentage,
        requirements_text=body.requirements_text,
        deadline=body.deadline,
        is_active=True,
        review_status=REVIEW_PENDING,  # waits for admin approval
    )
    index_scholarship(s)
    db.add(s)
    db.commit()
    return serialize_scholarships(db, [s], user)[0]


@router.patch("/{scholarship_id}")
def update_scholarship(scholarship_id: int, body: ScholarshipPatch, user: User = Depends(require_roles(ROLE_PROVIDER)), db: Session = Depends(get_db)):
    s = get_owned_scholarship(db, user, scholarship_id)
    data = body.model_dump(exclude_unset=True)
    text_changed = any(k in data for k in ("title", "description", "requirements_text"))
    for key, value in data.items():
        if value is None and key not in ("funding_percentage", "description"):
            continue  # explicit null on a required field = ignore
        setattr(s, key, (value or "").strip() if key == "description" else value)
    if s.funding_type == "Full":
        s.funding_percentage = 100
    if text_changed:
        index_scholarship(s)
    db.commit()
    return serialize_scholarships(db, [s], user)[0]


@router.delete("/{scholarship_id}", status_code=204)
def delete_scholarship(scholarship_id: int, user: User = Depends(require_roles(ROLE_PROVIDER)), db: Session = Depends(get_db)):
    s = get_owned_scholarship(db, user, scholarship_id)
    s.is_active = False  # soft delete: keeps the applications history
    s.is_deleted = True
    db.commit()


@router.get("/{scholarship_id}/applicants")
def scholarship_applicants(
    scholarship_id: int,
    status: str | None = None,
    user: User = Depends(require_roles(ROLE_PROVIDER, ROLE_ADMIN)),
    db: Session = Depends(get_db),
):
    if user.role == ROLE_ADMIN:
        s = db.get(Scholarship, scholarship_id)
        if s is None:
            raise ApiError(404, "NOT_FOUND", "Scholarship not found")
    else:
        s = get_owned_scholarship(db, user, scholarship_id)
    if status is not None and status not in APPLICATION_STATUSES:
        raise field_error("status", "Invalid status", where="query")

    apps = db.scalars(select(Application).where(Application.scholarship_id == s.id)).all()
    counts = {st: sum(1 for a in apps if a.status == st) for st in APPLICATION_STATUSES}
    selected = [a for a in apps if status is None or a.status == status]
    selected.sort(key=lambda a: a.ai_match_score if a.ai_match_score is not None else -1, reverse=True)  # ranked by AI score

    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({a.student_user_id for a in selected})))} if selected else {}
    profiles = {p.user_id: p for p in db.scalars(select(StudentProfile).where(StudentProfile.user_id.in_(list(users))))} if users else {}
    items = []
    for a in selected:
        student, profile = users.get(a.student_user_id), profiles.get(a.student_user_id)
        items.append(
            {
                "application_id": a.id, "student_user_id": a.student_user_id,
                "full_name": student.full_name if student else "", "email": student.email if student else "",
                "gpa": profile.gpa if profile else None, "major": profile.major if profile else None,
                "english_score": profile.english_score if profile else None,
                "ai_match_score": a.ai_match_score, "status": a.status, "applied_at": iso(a.applied_at),
                "statement_of_purpose": a.statement_of_purpose,
            }
        )
    return {"scholarship": {"id": s.id, "title": s.title, "deadline": iso(s.deadline)}, "counts": counts, "items": items, "total": len(items)}

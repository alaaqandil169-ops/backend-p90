"""Builds the exact JSON shapes of docs/API_CONTRACT.md."""
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import (
    ROLE_PROVIDER,
    ROLE_STUDENT,
    Application,
    Provider,
    SavedScholarship,
    Scholarship,
    StudentProfile,
    User,
)
from .services.matching import compute_match


def iso(dt: datetime | None) -> str | None:
    """Naive-UTC datetime -> '2027-01-30T23:59:00Z'."""
    return None if dt is None else dt.replace(microsecond=0).isoformat() + "Z"


def user_public(user: User) -> dict:
    out = {"id": user.id, "full_name": user.full_name, "email": user.email, "role": user.role, "created_at": iso(user.created_at)}
    if user.role == ROLE_PROVIDER:
        p = user.provider
        out["provider"] = {"id": p.id, "organization_name": p.organization_name, "is_verified": p.is_verified} if p else None
    return out


def completion(profile: StudentProfile | None) -> int:
    """degree 20 + major 20 + gpa 20 + english 10 + skills 10 + CV 20 = 100."""
    if profile is None:
        return 0
    pct = 0
    pct += 20 if profile.degree_level else 0
    pct += 20 if profile.major else 0
    pct += 20 if profile.gpa is not None else 0
    pct += 10 if profile.english_score else 0
    pct += 10 if profile.skills else 0
    pct += 20 if profile.cv_file_name else 0
    return pct


def profile_out(profile: StudentProfile) -> dict:
    return {
        "user_id": profile.user_id,
        "degree_level": profile.degree_level,
        "major": profile.major,
        "gpa": profile.gpa,
        "english_score": profile.english_score,
        "skills": list(profile.skills or []),
        "extracted_cv_text": profile.extracted_cv_text or "",
        "cv_file_name": profile.cv_file_name,
        "cv_file_size": profile.cv_file_size,
        "cv_uploaded_at": iso(profile.cv_uploaded_at),
        "completion": completion(profile),
    }


def application_out(a: Application) -> dict:
    return {
        "id": a.id, "scholarship_id": a.scholarship_id, "student_user_id": a.student_user_id,
        "ai_match_score": a.ai_match_score, "statement_of_purpose": a.statement_of_purpose,
        "status": a.status, "applied_at": iso(a.applied_at),
    }


def serialize_scholarships(db: Session, items: list[Scholarship], viewer: User | None) -> list[dict]:
    """Batch version (no N+1): providers, applicant counts, and the student-only extras are loaded in bulk."""
    if not items:
        return []
    ids = [s.id for s in items]
    providers = {p.id: p for p in db.scalars(select(Provider).where(Provider.id.in_({s.provider_id for s in items})))}
    counts = dict(
        db.execute(
            select(Application.scholarship_id, func.count()).where(Application.scholarship_id.in_(ids)).group_by(Application.scholarship_id)
        ).all()
    )

    is_student = viewer is not None and viewer.role == ROLE_STUDENT
    profile = saved = applications = None
    if is_student:
        profile = db.get(StudentProfile, viewer.id)
        saved = set(
            db.scalars(select(SavedScholarship.scholarship_id).where(SavedScholarship.student_user_id == viewer.id, SavedScholarship.scholarship_id.in_(ids)))
        )
        applications = {
            a.scholarship_id: a
            for a in db.scalars(select(Application).where(Application.student_user_id == viewer.id, Application.scholarship_id.in_(ids)))
        }

    out = []
    for s in items:
        provider = providers.get(s.provider_id)
        row = {
            "id": s.id,
            "provider_id": s.provider_id,
            "provider_name": provider.organization_name if provider else "",
            "provider_verified": bool(provider and provider.is_verified),
            "title": s.title,
            "description": s.description or "",
            "country": s.country,
            "target_degree": s.target_degree,
            "required_major": s.required_major,
            "min_gpa": s.min_gpa,
            "funding_type": s.funding_type,
            "funding_percentage": s.funding_percentage,
            "requirements_text": s.requirements_text or "",
            "deadline": iso(s.deadline),
            "is_active": s.is_active,
            "review_status": s.review_status,
            "created_at": iso(s.created_at),
            "applicants_count": counts.get(s.id, 0),
        }
        if is_student:
            application = applications.get(s.id)
            row["match"] = compute_match(profile, s)
            row["is_saved"] = s.id in saved
            row["application"] = (
                {"id": application.id, "status": application.status, "applied_at": iso(application.applied_at)} if application else None
            )
        out.append(row)
    return out

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import require_roles
from ..errors import ApiError, field_error
from ..models import (
    ROLE_STUDENT,
    Application,
    SavedScholarship,
    Scholarship,
    StudentProfile,
    User,
    utcnow,
)
from ..schemas import ProfileIn
from ..serializers import completion, iso, profile_out, serialize_scholarships
from ..services import cv as cv_service
from ..services.matching import extract_cv_skills
from .scholarships import clamp_page, paginate, public_conditions

router = APIRouter(prefix="/students", tags=["students"])
student_only = require_roles(ROLE_STUDENT)


def _profile(db: Session, user: User) -> StudentProfile:
    profile = db.get(StudentProfile, user.id)
    if profile is None:  # safety net for accounts created without a profile row
        profile = StudentProfile(user_id=user.id, skills=[], extracted_cv_text="")
        db.add(profile)
        db.flush()
    return profile


@router.get("/profile")
def get_profile(user: User = Depends(student_only), db: Session = Depends(get_db)):
    return profile_out(_profile(db, user))


@router.put("/profile")
def update_profile(body: ProfileIn, user: User = Depends(student_only), db: Session = Depends(get_db)):
    profile = _profile(db, user)
    profile.degree_level = body.degree_level
    profile.major = body.major
    profile.gpa = body.gpa
    profile.english_score = body.english_score
    profile.skills = body.skills
    db.commit()
    return profile_out(profile)


@router.post("/cv-upload")
def upload_cv(file: UploadFile = File(...), user: User = Depends(student_only), db: Session = Depends(get_db)):
    data = file.file.read(settings.CV_MAX_BYTES + 1)  # never read more than limit+1 into memory
    cv_service.validate_pdf(file.filename or "", data)
    text = cv_service.extract_text(data)  # raises 422 SCANNED_PDF / 415 for unreadable files
    extracted = extract_cv_skills(text)

    profile = _profile(db, user)
    old_file = profile.cv_stored_name
    merged = list(profile.skills or [])
    known = {s.lower() for s in merged}
    merged += [s for s in extracted if s.lower() not in known]

    profile.cv_stored_name = cv_service.save_pdf(data)
    profile.cv_file_name = (file.filename or "cv.pdf")[:255]
    profile.cv_file_size = len(data)
    profile.cv_uploaded_at = utcnow()
    profile.extracted_cv_text = text
    profile.skills = merged[:30]
    db.commit()
    cv_service.delete_pdf(old_file)

    return {
        "cv_file_name": profile.cv_file_name,
        "cv_file_size": profile.cv_file_size,
        "cv_uploaded_at": iso(profile.cv_uploaded_at),
        "extracted_cv_text": profile.extracted_cv_text,
        "skills": list(profile.skills),
        "completion": completion(profile),
    }


@router.get("/recommendations")
def recommendations(page: int = 1, page_size: int = 9, user: User = Depends(student_only), db: Session = Depends(get_db)):
    """Only eligible scholarships (hard filter), best match first."""
    page, page_size = clamp_page(page, page_size)
    scholarships = db.scalars(select(Scholarship).where(*public_conditions())).all()
    rows = [r for r in serialize_scholarships(db, scholarships, user) if r["match"]["is_eligible"]]
    rows.sort(key=lambda r: r["match"]["match_score"] or 0, reverse=True)
    return paginate(rows, page, page_size)


@router.get("/applications")
def my_applications(user: User = Depends(student_only), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Application, Scholarship)
        .join(Scholarship, Scholarship.id == Application.scholarship_id)
        .where(Application.student_user_id == user.id)
        .order_by(Application.applied_at.desc())
    ).all()
    items = [
        {
            "id": a.id, "scholarship_id": a.scholarship_id, "scholarship_title": s.title,
            "provider_name": s.provider.organization_name, "country": s.country,
            "ai_match_score": a.ai_match_score, "status": a.status, "applied_at": iso(a.applied_at), "deadline": iso(s.deadline),
        }
        for a, s in rows
    ]
    return {"items": items, "total": len(items)}


@router.get("/saved-scholarships")
def saved_scholarships(user: User = Depends(student_only), db: Session = Depends(get_db)):
    scholarships = db.scalars(
        select(Scholarship)
        .join(SavedScholarship, SavedScholarship.scholarship_id == Scholarship.id)
        .where(SavedScholarship.student_user_id == user.id, Scholarship.is_deleted.is_(False))
        .order_by(SavedScholarship.created_at.desc())
    ).all()
    items = serialize_scholarships(db, list(scholarships), user)
    return {"items": items, "total": len(items)}


@router.post("/saved-scholarships/{scholarship_id}", status_code=201)
def save_scholarship(scholarship_id: int, user: User = Depends(student_only), db: Session = Depends(get_db)):
    s = db.get(Scholarship, scholarship_id)
    if s is None or s.is_deleted:
        raise ApiError(404, "NOT_FOUND", "Scholarship not found")
    if db.get(SavedScholarship, (user.id, scholarship_id)) is None:
        db.add(SavedScholarship(student_user_id=user.id, scholarship_id=scholarship_id))
        try:
            db.commit()
        except IntegrityError:  # double click = already saved, not an error
            db.rollback()
    return {"scholarship_id": scholarship_id, "is_saved": True}


@router.delete("/saved-scholarships/{scholarship_id}", status_code=204)
def unsave_scholarship(scholarship_id: int, user: User = Depends(student_only), db: Session = Depends(get_db)):
    row = db.get(SavedScholarship, (user.id, scholarship_id))
    if row:
        db.delete(row)
        db.commit()

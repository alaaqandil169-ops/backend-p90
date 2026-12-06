from fastapi import APIRouter, Depends
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_provider_of, require_roles
from ..errors import ApiError
from ..models import (
    REVIEW_APPROVED,
    ROLE_PROVIDER,
    ROLE_STUDENT,
    STATUS_PENDING,
    Application,
    Scholarship,
    StudentProfile,
    User,
    utcnow,
)
from ..schemas import ApplyIn, StatusIn
from ..serializers import application_out
from ..services.matching import compute_match, is_profile_ready

router = APIRouter(prefix="/applications", tags=["applications"])


@router.post("/apply", status_code=201)
def apply(body: ApplyIn, user: User = Depends(require_roles(ROLE_STUDENT)), db: Session = Depends(get_db)):
    s = db.get(Scholarship, body.scholarship_id)
    if s is None or s.is_deleted or not s.is_active or s.review_status != REVIEW_APPROVED:
        raise ApiError(404, "NOT_FOUND", "Scholarship not found")
    if s.deadline < utcnow():
        raise ApiError(400, "DEADLINE_PASSED", "Deadline has passed")
    profile = db.get(StudentProfile, user.id)
    if not is_profile_ready(profile):
        raise ApiError(400, "PROFILE_INCOMPLETE", "Complete your academic profile and upload your CV first")
    exists = db.query(Application.id).filter_by(scholarship_id=s.id, student_user_id=user.id).first()
    if exists:
        raise ApiError(409, "ALREADY_APPLIED", "You already applied to this scholarship")

    application = Application(
        scholarship_id=s.id,
        student_user_id=user.id,  # from the JWT, never from the body
        statement_of_purpose=body.statement_of_purpose,
        ai_match_score=compute_match(profile, s)["match_score"],
        status=STATUS_PENDING,
    )
    db.add(application)
    try:
        db.commit()
    except IntegrityError:  # double submit race → unique(scholarship, student)
        db.rollback()
        raise ApiError(409, "ALREADY_APPLIED", "You already applied to this scholarship")
    return application_out(application)


@router.patch("/{application_id}/status")
def set_status(application_id: int, body: StatusIn, user: User = Depends(require_roles(ROLE_PROVIDER)), db: Session = Depends(get_db)):
    application = db.get(Application, application_id)
    if application is None:
        raise ApiError(404, "NOT_FOUND", "Application not found")
    scholarship = db.get(Scholarship, application.scholarship_id)
    if scholarship.provider_id != get_provider_of(db, user).id:
        raise ApiError(403, "FORBIDDEN", "You do not own this scholarship")
    application.status = body.status
    db.commit()
    return application_out(application)

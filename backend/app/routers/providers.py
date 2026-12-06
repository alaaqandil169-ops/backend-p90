from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_provider_of, require_roles
from ..models import (
    ROLE_PROVIDER,
    STATUS_ACCEPTED,
    STATUS_SHORTLISTED,
    Application,
    Scholarship,
    User,
)
from ..serializers import serialize_scholarships

router = APIRouter(prefix="/providers/me", tags=["providers"])


@router.get("/scholarships")
def my_scholarships(user: User = Depends(require_roles(ROLE_PROVIDER)), db: Session = Depends(get_db)):
    provider = get_provider_of(db, user)
    rows = db.scalars(
        select(Scholarship).where(Scholarship.provider_id == provider.id, Scholarship.is_deleted.is_(False)).order_by(Scholarship.created_at.desc())
    ).all()
    items = serialize_scholarships(db, list(rows), user)
    return {"items": items, "total": len(items)}


@router.get("/stats")
def my_stats(user: User = Depends(require_roles(ROLE_PROVIDER)), db: Session = Depends(get_db)):
    provider = get_provider_of(db, user)
    ids = select(Scholarship.id).where(Scholarship.provider_id == provider.id, Scholarship.is_deleted.is_(False))
    scholarships_count = db.scalar(select(func.count()).select_from(ids.subquery())) or 0
    by_status = dict(
        db.execute(select(Application.status, func.count()).where(Application.scholarship_id.in_(ids)).group_by(Application.status)).all()
    )
    return {
        "scholarships_count": scholarships_count,
        "applicants_count": sum(by_status.values()),
        "shortlisted_count": by_status.get(STATUS_SHORTLISTED, 0),
        "accepted_count": by_status.get(STATUS_ACCEPTED, 0),
    }

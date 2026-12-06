"""Database tables.

Table names follow the project document (Users, StudentProfiles, Providers, Scholarships,
Applications, SavedScholarships). Datetimes are stored as naive UTC.

Foreign keys: only Scholarships -> Applications/SavedScholarships (and Users -> profile rows)
cascade. Everything else is NO ACTION on purpose: SQL Server rejects schemas with several
cascade paths, and users/scholarships are soft-deleted anyway.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

# ---- exact strings shared with the frontend (docs/API_CONTRACT.md §1.1) ----
ROLE_STUDENT, ROLE_PROVIDER, ROLE_ADMIN = "Student", "Provider", "Admin"
STATUS_PENDING, STATUS_SHORTLISTED, STATUS_ACCEPTED, STATUS_REJECTED = "Pending", "Shortlisted", "Accepted", "Rejected"
APPLICATION_STATUSES = (STATUS_PENDING, STATUS_SHORTLISTED, STATUS_ACCEPTED, STATUS_REJECTED)
DEGREES = ("Bachelor", "Master", "PhD")
FUNDING_TYPES = ("Full", "Partial")
REVIEW_PENDING, REVIEW_APPROVED, REVIEW_REJECTED = "Pending", "Approved", "Rejected"


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class User(Base):
    __tablename__ = "Users"
    __table_args__ = (CheckConstraint(_in("role", (ROLE_STUDENT, ROLE_PROVIDER, ROLE_ADMIN)), name="ck_users_role"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)  # stored lowercase
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    provider: Mapped[Optional["Provider"]] = relationship(back_populates="user", uselist=False)
    student_profile: Mapped[Optional["StudentProfile"]] = relationship(back_populates="user", uselist=False)


class Provider(Base):
    __tablename__ = "Providers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("Users.id", ondelete="CASCADE"), unique=True)
    organization_name: Mapped[str] = mapped_column(String(250))
    country: Mapped[str] = mapped_column(String(10))
    official_website: Mapped[str] = mapped_column(String(300), default="")
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    user: Mapped[User] = relationship(back_populates="provider")


class StudentProfile(Base):
    __tablename__ = "StudentProfiles"
    __table_args__ = (
        CheckConstraint("gpa IS NULL OR (gpa >= 0 AND gpa <= 4)", name="ck_profile_gpa"),
        CheckConstraint("degree_level IS NULL OR " + _in("degree_level", DEGREES), name="ck_profile_degree"),
    )

    user_id: Mapped[int] = mapped_column(ForeignKey("Users.id", ondelete="CASCADE"), primary_key=True)
    degree_level: Mapped[Optional[str]] = mapped_column(String(20))
    major: Mapped[Optional[str]] = mapped_column(String(60))
    gpa: Mapped[Optional[float]] = mapped_column(Float)  # 4.0 scale
    english_score: Mapped[Optional[float]] = mapped_column(Float)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    extracted_cv_text: Mapped[str] = mapped_column(Text, default="")
    cv_file_name: Mapped[Optional[str]] = mapped_column(String(255))
    cv_stored_name: Mapped[Optional[str]] = mapped_column(String(100))  # random name on disk
    cv_file_size: Mapped[Optional[int]] = mapped_column(Integer)
    cv_uploaded_at: Mapped[Optional[datetime]] = mapped_column(DateTime)

    user: Mapped[User] = relationship(back_populates="student_profile")


class Scholarship(Base):
    __tablename__ = "Scholarships"
    __table_args__ = (
        CheckConstraint("min_gpa >= 0 AND min_gpa <= 4", name="ck_sch_min_gpa"),
        CheckConstraint(_in("target_degree", DEGREES), name="ck_sch_degree"),
        CheckConstraint(_in("funding_type", FUNDING_TYPES), name="ck_sch_funding"),
        CheckConstraint(_in("review_status", (REVIEW_PENDING, REVIEW_APPROVED, REVIEW_REJECTED)), name="ck_sch_review"),
        CheckConstraint("funding_percentage IS NULL OR (funding_percentage >= 1 AND funding_percentage <= 100)", name="ck_sch_pct"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("Providers.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    country: Mapped[str] = mapped_column(String(10), index=True)
    target_degree: Mapped[str] = mapped_column(String(20), index=True)
    required_major: Mapped[str] = mapped_column(String(60), default="Any")
    min_gpa: Mapped[float] = mapped_column(Float)
    funding_type: Mapped[str] = mapped_column(String(10))
    funding_percentage: Mapped[Optional[int]] = mapped_column(Integer)
    requirements_text: Mapped[str] = mapped_column(Text, default="")
    deadline: Mapped[datetime] = mapped_column(DateTime)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)  # soft delete
    review_status: Mapped[str] = mapped_column(String(10), default=REVIEW_PENDING, index=True)
    keywords: Mapped[list] = mapped_column(JSON, default=list)  # skills found in the text (computed once)
    embedding: Mapped[Optional[list]] = mapped_column(JSON)  # only when EMBEDDING_BACKEND=sbert
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    provider: Mapped[Provider] = relationship()


class Application(Base):
    __tablename__ = "Applications"
    __table_args__ = (
        UniqueConstraint("scholarship_id", "student_user_id", name="uq_application_once"),
        CheckConstraint(_in("status", APPLICATION_STATUSES), name="ck_app_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scholarship_id: Mapped[int] = mapped_column(ForeignKey("Scholarships.id", ondelete="CASCADE"), index=True)
    student_user_id: Mapped[int] = mapped_column(ForeignKey("Users.id"), index=True)
    statement_of_purpose: Mapped[str] = mapped_column(Text)
    ai_match_score: Mapped[Optional[float]] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(12), default=STATUS_PENDING, index=True)
    applied_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class SavedScholarship(Base):
    __tablename__ = "SavedScholarships"

    student_user_id: Mapped[int] = mapped_column(ForeignKey("Users.id"), primary_key=True)
    scholarship_id: Mapped[int] = mapped_column(ForeignKey("Scholarships.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

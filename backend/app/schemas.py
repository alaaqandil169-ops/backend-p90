"""Request bodies (Pydantic). Responses are built by hand in serializers.py to match the contract exactly."""
from datetime import datetime, timezone
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field, StringConstraints, field_validator

Degree = Literal["Bachelor", "Master", "PhD"]
Funding = Literal["Full", "Partial"]
AppStatus = Literal["Pending", "Shortlisted", "Accepted", "Rejected"]

Text1 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _to_naive_utc(value: datetime) -> datetime:
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


class RegisterIn(BaseModel):
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=255)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    role: str
    organization_name: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)]] = None
    country: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=10)]] = None
    official_website: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]] = None


class LoginIn(BaseModel):
    email: str
    password: str


class ProfileIn(BaseModel):
    degree_level: Degree
    major: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    gpa: float = Field(ge=0, le=4)
    english_score: Optional[float] = Field(default=None, ge=0, le=9)
    skills: list[str] = Field(default_factory=list)

    @field_validator("skills")
    @classmethod
    def _clean_skills(cls, value: list[str]) -> list[str]:
        seen, out = set(), []
        for item in value:
            item = (item or "").strip()[:60]
            if item and item.lower() not in seen:
                seen.add(item.lower())
                out.append(item)
        return out[:30]


class ScholarshipCreate(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    country: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]
    target_degree: Degree
    required_major: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    min_gpa: float = Field(ge=0, le=4)
    funding_type: Funding
    funding_percentage: Optional[int] = Field(default=None, ge=1, le=100)
    description: Optional[str] = ""
    requirements_text: Text1
    deadline: datetime

    @field_validator("deadline")
    @classmethod
    def _deadline(cls, value: datetime) -> datetime:
        return _to_naive_utc(value)


class ScholarshipPatch(BaseModel):
    title: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]] = None
    country: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]] = None
    target_degree: Optional[Degree] = None
    required_major: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]] = None
    min_gpa: Optional[float] = Field(default=None, ge=0, le=4)
    funding_type: Optional[Funding] = None
    funding_percentage: Optional[int] = Field(default=None, ge=1, le=100)
    description: Optional[str] = None
    requirements_text: Optional[Text1] = None
    deadline: Optional[datetime] = None
    is_active: Optional[bool] = None

    @field_validator("deadline")
    @classmethod
    def _deadline(cls, value: Optional[datetime]) -> Optional[datetime]:
        return _to_naive_utc(value) if value else value


class ApplyIn(BaseModel):
    scholarship_id: int
    statement_of_purpose: Annotated[str, StringConstraints(strip_whitespace=True, min_length=50, max_length=2000)]


class StatusIn(BaseModel):
    status: AppStatus


class VerifyIn(BaseModel):
    is_verified: bool = True


class ReviewIn(BaseModel):
    review_status: Literal["Approved", "Rejected"]

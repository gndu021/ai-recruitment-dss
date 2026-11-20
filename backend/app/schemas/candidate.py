from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..models import CandidateStatus
from .cv import ExtractedProfileRead
from .evaluation import EvaluationRead
from .interview import InterviewAnalysisRead


class CandidateCreate(BaseModel):
    anonymized_code: str | None = Field(default=None, pattern=r"^CAND-\d{3,}$")
    consent_verified: bool
    cv_text: str | None = None

    @field_validator("consent_verified")
    @classmethod
    def consent_required(cls, v: bool) -> bool:
        if not v:
            raise ValueError("consent_verified must be true before a candidate record is created")
        return v


class CandidateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    anonymized_code: str
    consent_verified: bool
    status: CandidateStatus
    created_at: datetime
    updated_at: datetime


class CandidateDetail(CandidateRead):
    cv_text: str | None = None
    extracted_profile: ExtractedProfileRead | None = None
    interview_analysis: InterviewAnalysisRead | None = None
    evaluation: EvaluationRead | None = None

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
    erased_at: datetime | None = None


class CandidateSummary(CandidateRead):
    """Row of the candidate list: latest evaluation summary and review signals, no candidate data."""
    cv_score: float | None = None
    interview_score: float | None = None
    total_indicative_score: float | None = None
    final_status: str | None = None          # None = not scored yet
    model_version: str | None = None
    has_cv: bool = False
    has_interview: bool = False
    warning_count: int = 0                   # CV extraction warnings
    interview_checks: int = 0                # transcript segments flagged for review


class CandidateDetail(CandidateRead):
    cv_text: str | None = None
    has_interview_media: bool = False        # a recording can be played via /interview-media
    extracted_profile: ExtractedProfileRead | None = None
    interview_analysis: InterviewAnalysisRead | None = None
    evaluation: EvaluationRead | None = None


class CandidateErase(BaseModel):
    """DELETE /candidates/{id} body. Typing the code again confirms the irreversible erasure."""
    anonymized_code: str
    reason: str = Field(min_length=15)


class ErasureReceipt(BaseModel):
    anonymized_code: str
    erased_at: datetime
    removed: dict[str, int]
    kept: list[str]

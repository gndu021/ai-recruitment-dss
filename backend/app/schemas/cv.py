"""CV parser output contract (ExtractedProfile)."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from .common import VerificationStatus


class EvidenceSpan(BaseModel):
    """Exact, verifiable location of a claim in the raw CV text."""
    source_snippet: str = Field(min_length=1)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    page_num: int | None = None
    verification_status: VerificationStatus = VerificationStatus.verified


class SkillItem(EvidenceSpan):
    name: str


class ProjectItem(EvidenceSpan):
    title: str
    tech_stack: list[str] = []
    summary: str | None = None


class EducationItem(EvidenceSpan):
    # Institution name is intentionally NOT extracted (university prestige is excluded).
    degree: str | None = None
    field: str | None = None


class ExperienceItem(EvidenceSpan):
    title: str
    summary: str | None = None


class SectionStatus(BaseModel):
    skills: VerificationStatus
    projects: VerificationStatus
    education: VerificationStatus
    experience: VerificationStatus


class ExtractedProfileData(BaseModel):
    """What every CV extractor (rule-based or LLM) must return."""
    skills: list[SkillItem] = []
    projects: list[ProjectItem] = []
    education: list[EducationItem] = []
    experience: list[ExperienceItem] = []
    section_status: SectionStatus
    extraction_confidence: float | None = Field(default=None, ge=0, le=1)
    extractor: str


class ExtractedProfileRead(ExtractedProfileData):
    model_config = ConfigDict(from_attributes=True)

    created_at: datetime

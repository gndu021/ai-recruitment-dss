"""CV parser output contract (ExtractedProfile)."""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from .common import VerificationStatus


class SourceRef(BaseModel):
    """Exact, verifiable location of text in the raw CV."""
    source_snippet: str = Field(min_length=1)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    page_num: int | None = None


class EvidenceSpan(SourceRef):
    verification_status: VerificationStatus = VerificationStatus.verified


class SkillItem(EvidenceSpan):
    name: str
    # Where the skill is actually used (projects/experience). Empty => listed only.
    evidence: list[SourceRef] = []


class ProjectFieldStatus(BaseModel):
    """Per-field verification. Defaults to not_verified: unknown is never assumed present."""
    tech_stack: VerificationStatus = VerificationStatus.not_verified
    role: VerificationStatus = VerificationStatus.not_verified
    summary: VerificationStatus = VerificationStatus.not_verified


class ProjectItem(EvidenceSpan):
    title: str
    tech_stack: list[str] = []
    # Candidate's own contribution as stated in the CV (verbatim clause), None if unstated.
    role: str | None = None
    summary: str | None = None
    field_status: ProjectFieldStatus = ProjectFieldStatus()


class EducationItem(EvidenceSpan):
    # Institution name is intentionally NOT extracted (university prestige is excluded).
    degree: str | None = None
    field: str | None = None


class ExperienceItem(EvidenceSpan):
    title: str
    summary: str | None = None


class CertificateItem(EvidenceSpan):
    """Certificate, course or training as written in the CV (cv_rubric.json: certificates)."""
    name: str


class SectionStatus(BaseModel):
    skills: VerificationStatus
    projects: VerificationStatus
    education: VerificationStatus
    experience: VerificationStatus
    # Default keeps profiles stored before certificates were extracted valid.
    certificates: VerificationStatus = VerificationStatus.not_verified


class UnsupportedSkill(SourceRef):
    """A skill listed in the CV with no supporting evidence anywhere else in it."""
    name: str


class WarningCode(str, Enum):
    """Shared with the IE dataset answer keys (expected_flags)."""
    not_verified = "not_verified"
    needs_clarification = "needs_clarification"
    unsupported_skills = "unsupported_skills"
    title_task_mismatch = "title_task_mismatch"
    tutorial_level_projects = "tutorial_level_projects"
    unverifiable_claim = "unverifiable_claim"
    excluded_personal_data_present = "excluded_personal_data_present"
    nonstandard_headers = "nonstandard_headers"
    prompt_injection = "prompt_injection"


class ExtractionWarning(BaseModel):
    code: WarningCode
    message: str
    evidence: list[SourceRef] = []


class ExtractedProfileData(BaseModel):
    """What every CV extractor (rule-based or LLM) must return."""
    skills: list[SkillItem] = []
    projects: list[ProjectItem] = []
    education: list[EducationItem] = []
    experience: list[ExperienceItem] = []
    certificates: list[CertificateItem] = []
    section_status: SectionStatus
    unsupported_skills: list[UnsupportedSkill] = []
    warnings: list[ExtractionWarning] = []
    extraction_confidence: float | None = Field(default=None, ge=0, le=1)
    extractor: str


class ExtractedProfileRead(ExtractedProfileData):
    model_config = ConfigDict(from_attributes=True)

    created_at: datetime

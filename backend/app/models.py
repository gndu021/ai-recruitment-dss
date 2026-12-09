"""Shared ORM schema (project_guide.md section 4). PostgreSQL-compatible; SQLite for local dev.

Change this file only together with a new Alembic migration (see backend/migrations).
"""
import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint, Uuid)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CandidateStatus(str, enum.Enum):
    uploaded = "uploaded"
    parsed = "parsed"
    scored = "scored"
    reviewed = "reviewed"
    erased = "erased"          # candidate data deleted on request (KVKK); tombstone keeps the code


class UserRole(str, enum.Enum):
    """CLAUDE.md 0.1: two roles only. Separation of duties: IE/Admin changes the scoring model,
    HR reviewers handle candidates, scores and overrides."""
    hr_reviewer = "hr_reviewer"
    ie_admin = "ie_admin"


class User(Base):
    """Staff account (reviewers / IE admins). Created with `python -m app.users`; no sign-up."""
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    full_name: Mapped[str | None] = mapped_column(String(200))
    role: Mapped[UserRole] = mapped_column(Enum(UserRole, native_enum=False, length=20))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class JobRole(Base):
    __tablename__ = "job_roles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    rubrics: Mapped[list["RubricConfig"]] = relationship(back_populates="job_role")


class RubricConfig(Base):
    __tablename__ = "rubric_configs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    job_role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job_roles.id"))
    rubric_key: Mapped[str] = mapped_column(String(100))
    version: Mapped[str] = mapped_column(String(20))
    # Flat list of all criteria, each tagged with its "component" (analyzers read this).
    criteria: Mapped[list] = mapped_column(JSONType)
    # Components with weights and criteria (two-stage model); see schemas/rubric.py:Component.
    components: Mapped[list] = mapped_column(JSONType, default=list)
    excluded_criteria: Mapped[list] = mapped_column(JSONType)
    governance: Mapped[dict] = mapped_column(JSONType)
    approved_by: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job_role: Mapped[JobRole] = relationship(back_populates="rubrics")


class Candidate(Base):
    __tablename__ = "candidates"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    anonymized_code: Mapped[str] = mapped_column(String(20), unique=True)
    consent_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    cv_file_path: Mapped[str | None] = mapped_column(String(500))
    # Raw text extracted locally from the CV; required to verify every source_snippet
    # (project_guide.md 2.2 rule 4). Not part of the guide's original entity list.
    cv_text: Mapped[str | None] = mapped_column(Text)
    interview_media_path: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[CandidateStatus] = mapped_column(
        Enum(CandidateStatus, native_enum=False, length=20), default=CandidateStatus.uploaded)
    erased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    extracted_profile: Mapped["ExtractedProfile | None"] = relationship(
        back_populates="candidate", cascade="all, delete-orphan")
    interview_analysis: Mapped["InterviewAnalysis | None"] = relationship(
        back_populates="candidate", cascade="all, delete-orphan")
    evaluations: Mapped[list["EvaluationScore"]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan")


class ExtractedProfile(Base):
    __tablename__ = "extracted_profiles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidates.id"), unique=True)
    skills: Mapped[list] = mapped_column(JSONType, default=list)
    projects: Mapped[list] = mapped_column(JSONType, default=list)
    education: Mapped[list] = mapped_column(JSONType, default=list)
    experience: Mapped[list] = mapped_column(JSONType, default=list)
    certificates: Mapped[list] = mapped_column(JSONType, default=list)
    section_status: Mapped[dict] = mapped_column(JSONType, default=dict)
    unsupported_skills: Mapped[list] = mapped_column(JSONType, default=list)
    warnings: Mapped[list] = mapped_column(JSONType, default=list)
    extraction_confidence: Mapped[float | None] = mapped_column(Float)
    extractor: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    candidate: Mapped[Candidate] = relationship(back_populates="extracted_profile")


class InterviewAnalysis(Base):
    __tablename__ = "interview_analyses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidates.id"), unique=True)
    transcript_segments: Mapped[list] = mapped_column(JSONType, default=list)
    rubric_observations: Mapped[list] = mapped_column(JSONType, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    candidate: Mapped[Candidate] = relationship(back_populates="interview_analysis")


class EvaluationScore(Base):
    __tablename__ = "evaluation_scores"
    __table_args__ = (UniqueConstraint("candidate_id", "rubric_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidates.id"))
    rubric_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rubric_configs.id"))
    # Flat list of criterion scores, each tagged with component_id.
    criterion_scores: Mapped[list] = mapped_column(JSONType, default=list)
    # Per-component summary: component_id, weight, score, status, required_for_final, not_verified_criteria.
    component_scores: Mapped[list] = mapped_column(JSONType, default=list)
    # Final score; None until every required component is complete.
    total_indicative_score: Mapped[float | None] = mapped_column(Float)
    complete: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewer_override_reason: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    candidate: Mapped[Candidate] = relationship(back_populates="evaluations")
    rubric: Mapped[RubricConfig] = relationship()


class TrialSession(Base):
    """One participant reviewing one candidate in the reviewer study (R9 time, R10 agreement).

    Trial ratings are kept here, never in evaluation_scores, so several participants can rate the
    same candidate without overwriting each other or the candidate's real evaluation."""
    __tablename__ = "trial_sessions"
    __table_args__ = (UniqueConstraint("participant_id", "candidate_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    participant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidates.id"))
    rubric_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rubric_configs.id"))
    condition: Mapped[str] = mapped_column(String(20))          # "assisted" | "unassisted"
    position: Mapped[int] = mapped_column(Integer)              # order within the participant's plan
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_sec: Mapped[float | None] = mapped_column(Float)
    ratings: Mapped[dict | None] = mapped_column(JSONType)       # component -> criterion -> rating input
    result: Mapped[dict | None] = mapped_column(JSONType)        # engine output (scores, breakdown)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    participant: Mapped[User] = relationship()
    candidate: Mapped[Candidate] = relationship()


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String(200))
    actor_role: Mapped[str | None] = mapped_column(String(50))
    reason: Mapped[str | None] = mapped_column(Text)
    before: Mapped[dict | None] = mapped_column(JSONType)
    after: Mapped[dict | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

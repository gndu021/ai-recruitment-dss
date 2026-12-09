"""Reviewer-study contracts (R9 review time, R10 inter-rater agreement)."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from .candidate import CandidateDetail
from .evaluation import ComponentRatings

Condition = Literal["assisted", "unassisted"]
SessionStatus = Literal["not_started", "in_progress", "submitted"]


class TrialSessionSummary(BaseModel):
    id: UUID
    position: int
    condition: Condition
    anonymized_code: str
    status: SessionStatus
    started_at: datetime | None = None
    submitted_at: datetime | None = None


class TrialSessionView(TrialSessionSummary):
    """What the participant may see for this session. Unassisted: raw CV text and the recording
    only (no extracted evidence, transcript or observations). Neither condition shows the
    candidate's stored evaluation."""
    candidate: CandidateDetail
    decision_support_only: Literal[True] = True


class TrialSubmit(BaseModel):
    """Participant's ratings for both components (null = not verified; "confirmed_absent" where allowed)."""
    ratings: ComponentRatings

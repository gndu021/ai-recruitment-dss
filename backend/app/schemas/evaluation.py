"""Scoring contract (EvaluationScore). Totals are computed only by scoring_engine."""
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from .common import ADVISORY_NOTICE

Rating = Annotated[float, Field(ge=0, le=100)]


class CriterionScore(BaseModel):
    criterion_id: str
    weight: float
    ai_suggested_score: Rating | None = None
    human_final_score: Rating | None = None
    weighted_contribution: float | None = None
    status: Literal["scored", "not_verified"]
    evidence: list[dict] = []


class ScoreRequest(BaseModel):
    """Reviewer-confirmed ratings (0-100). null or omitted = not_verified, never zero."""
    ratings: dict[str, Rating | None] = {}


class SimulateRequest(BaseModel):
    """Stateless what-if scoring for live weight-sensitivity sliders (nothing is persisted)."""
    ratings: dict[str, Rating | None]
    weights: dict[str, float] | None = None


class OverrideRequest(BaseModel):
    """PATCH /candidates/{id}/override body (implemented in feat/scoring-rubric)."""
    criterion_id: str
    human_final_score: Rating | None
    reason: str = Field(min_length=5)


class EvaluationRead(BaseModel):
    candidate_id: UUID | None = None
    rubric_id: UUID | None = None
    rubric_version: str
    total_indicative_score: float
    complete: bool
    not_verified_criteria: list[str]
    criterion_scores: list[CriterionScore]
    reviewer_override_reason: str | None = None
    updated_at: datetime | None = None
    advisory_notice: str = ADVISORY_NOTICE
    decision_support_only: Literal[True] = True

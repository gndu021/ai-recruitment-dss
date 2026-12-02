"""Scoring contract (EvaluationScore). Totals are computed only by scoring_engine."""
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from .common import ADVISORY_NOTICE

Rating = Annotated[float, Field(ge=0, le=100)]
# "confirmed_absent": the reviewer checked the CV and the section is not there. Allowed only for
# criteria with an absence_policy in the rubric; the engine then uses the rubric's absent_score.
ConfirmedAbsent = Literal["confirmed_absent"]
RatingInput = Rating | ConfirmedAbsent | None
# component_id -> criterion_id -> rating (null = not_verified, never zero)
ComponentRatings = dict[str, dict[str, RatingInput]]


class OverrideInfo(BaseModel):
    """Last reviewer override of a criterion (full history is in the audit log)."""
    previous_score: Rating | ConfirmedAbsent | None
    by: str
    role: str
    reason: str
    at: datetime


class CriterionScore(BaseModel):
    criterion_id: str
    component_id: str
    weight: float
    ai_suggested_score: Rating | None = None
    human_final_score: Rating | None = None
    weighted_contribution: float | None = None
    status: Literal["scored", "not_verified", "confirmed_absent"]
    absence_rule_status: Literal["pending_ie_approval", "team_approved", "ie_approved"] | None = None
    evidence: list[dict] = []
    override: OverrideInfo | None = None


class ComponentScore(BaseModel):
    component_id: str
    weight: float
    required_for_final: bool
    score: float | None
    status: Literal["complete", "incomplete", "missing"]
    not_verified_criteria: list[str]
    criterion_scores: list[CriterionScore]


class ScoreRequest(BaseModel):
    """Reviewer-confirmed ratings per component. A component left out has not been assessed."""
    ratings: ComponentRatings = {}


class SimulateRequest(BaseModel):
    """Stateless what-if scoring for the live weight-sensitivity sliders (nothing is persisted)."""
    ratings: ComponentRatings
    weights: dict[str, dict[str, float]] | None = None
    component_weights: dict[str, float] | None = None


class SensitivityRequest(BaseModel):
    """Candidate weights for the IE what-if check (same shape as PUT /rubrics/active, no reason)."""
    weights: dict[str, dict[str, float]] | None = None
    component_weights: dict[str, float] | None = None


class SensitivityRow(BaseModel):
    candidate_id: UUID
    anonymized_code: str
    current_score: float | None
    new_score: float | None
    final_status: Literal["complete", "incomplete", "missing_component"]
    current_rank: int | None
    new_rank: int | None


class SensitivityResult(BaseModel):
    model_version: str
    rows: list[SensitivityRow]
    other_versions_exist: bool          # evaluations under older model versions are not included
    decision_support_only: Literal[True] = True


class OverrideRequest(BaseModel):
    """PATCH /candidates/{id}/override body. human_final_score null = not_verified,
    "confirmed_absent" = section confirmed absent in the CV (criteria with an absence_policy only)."""
    component_id: str
    criterion_id: str
    human_final_score: RatingInput
    reason: str = Field(min_length=15)


class EvaluationRead(BaseModel):
    candidate_id: UUID | None = None
    rubric_id: UUID | None = None
    model_version: str
    total_indicative_score: float | None
    final_status: Literal["complete", "incomplete", "missing_component"]
    complete: bool
    missing_components: list[str]
    components: list[ComponentScore]
    reviewer_override_reason: str | None = None
    updated_at: datetime | None = None
    advisory_notice: str = ADVISORY_NOTICE
    decision_support_only: Literal[True] = True

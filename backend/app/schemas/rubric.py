"""Rubric contract. Every rubric file is validated against RubricDefinition on load."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

WEIGHT_TOLERANCE = 1e-6

# Score bands shared by every criterion and by the IE dataset answer keys (0-100 scale).
STANDARD_BANDS: tuple[tuple[int, int], ...] = ((0, 20), (21, 50), (51, 80), (81, 100))

# Safeguard: these exclusions may never be removed from a rubric (project_guide.md 3.3, CLAUDE.md 2).
REQUIRED_EXCLUSIONS = frozenset({
    "university_prestige", "hobbies", "accent", "inferred_personality",
    "emotional_appearance", "natural_language_fluency",
})


class ScoringRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    range: tuple[int, int]
    label: str
    description: str


class Criterion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    name: str
    weight: float = Field(ge=0, le=1)
    assessment_basis: str | None = None
    evidence_sources: list[Literal["cv", "interview", "coding_exercise"]] = Field(min_length=1)
    keywords: list[str] = []
    scoring_rules: list[ScoringRule] = Field(min_length=1)
    missing_data_policy: str | None = None
    note: str | None = None

    @field_validator("scoring_rules")
    @classmethod
    def rules_use_standard_bands(cls, rules: list[ScoringRule]) -> list[ScoringRule]:
        ordered = sorted(rules, key=lambda r: r.range[0])
        if tuple(r.range for r in ordered) != STANDARD_BANDS:
            raise ValueError(f"scoring_rules must use exactly the standard bands {list(STANDARD_BANDS)}")
        return ordered


class ExcludedCriterion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    reason: str = Field(min_length=1)


class Governance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_support_only: Literal[True]
    human_review_required: Literal[True]
    weights_must_sum_to: Literal[1.0] = 1.0


class ScoreRange(BaseModel):
    min: Literal[0] = 0
    max: Literal[100] = 100


class RubricDefinition(BaseModel):
    """Shape of /rubrics/*.json files (owned by the IE team)."""
    model_config = ConfigDict(extra="forbid")

    rubric_id: str
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    role: str
    owner: str
    description: str | None = None
    score_range: ScoreRange = ScoreRange()
    criteria: list[Criterion] = Field(min_length=1)
    excluded_criteria: list[ExcludedCriterion]
    governance: Governance

    @model_validator(mode="after")
    def check_constraints(self) -> "RubricDefinition":
        ids = [c.id for c in self.criteria]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate criterion ids")
        excluded = {e.id for e in self.excluded_criteria}
        missing = REQUIRED_EXCLUSIONS - excluded
        if missing:
            raise ValueError(f"Required excluded_criteria missing: {sorted(missing)}")
        clash = excluded.intersection(ids)
        if clash:
            raise ValueError(f"Excluded criteria used as scoring criteria: {sorted(clash)}")
        total = sum(c.weight for c in self.criteria)
        if abs(total - 1.0) > WEIGHT_TOLERANCE:
            raise ValueError(f"Criterion weights must sum to 1.0 (got {total:.6f})")
        return self


class RubricRead(BaseModel):
    id: UUID
    rubric_key: str
    job_role_title: str
    version: str
    criteria: list[Criterion]
    excluded_criteria: list[ExcludedCriterion]
    governance: Governance
    approved_by: str
    is_active: bool
    created_at: datetime


class RubricWeightsUpdate(BaseModel):
    """PUT /rubrics/active body (implemented in feat/scoring-rubric; IE/Admin role only)."""
    weights: dict[str, float]
    reason: str = Field(min_length=5)

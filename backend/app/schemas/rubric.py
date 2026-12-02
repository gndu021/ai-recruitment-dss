"""Scoring model contract (two-stage weighted sum, IE-owned files in /rubrics).

rubrics/scoring_model.json   -> ScoringModelFile   (components, weights, exclusions, governance)
rubrics/<component>_rubric.json -> ComponentRubric (criteria of one component)
Both are combined into ScoringModelDefinition by scoring_engine.load_scoring_model().
"""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

WEIGHT_TOLERANCE = 1e-6

# Score bands shared by every criterion and by the IE answer keys (0-100 scale).
STANDARD_BANDS: tuple[tuple[int, int], ...] = ((0, 20), (21, 50), (51, 80), (81, 100))

# Safeguard: these exclusions may never be removed (project_guide.md 3.3, CLAUDE.md 2, IE CV checklist).
REQUIRED_EXCLUSIONS = frozenset({
    "university_prestige", "hobbies", "accent", "inferred_personality",
    "emotional_appearance", "natural_language_fluency", "age", "city", "gpa",
})

# Evidence a component may use. Keeps CV information out of the interview score and vice versa.
COMPONENT_SOURCES: dict[str, frozenset[str]] = {
    "cv": frozenset({"cv"}),
    "interview": frozenset({"interview"}),
    "coding_exercise": frozenset({"coding_exercise"}),
}

ID_PATTERN = r"^[a-z][a-z0-9_]*$"


def check_weight_sum(weights, what: str) -> None:
    total = sum(weights)
    if abs(total - 1.0) > WEIGHT_TOLERANCE:
        raise ValueError(f"{what} must sum to 1.0 (got {total:.6f})")


class ScoringRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    range: tuple[int, int]
    label: str
    description: str


LOWEST_BAND = STANDARD_BANDS[0]


class AbsencePolicy(BaseModel):
    """IE rule for a CV section that juniors often lack (project_guide.md 2.1 rule 4: missing data
    is never zero "without reviewer inspection"). A reviewer who has checked the CV may confirm that
    the section is absent; the criterion is then rated `absent_score` (lowest band) instead of
    staying not_verified. Never applied automatically."""
    model_config = ConfigDict(extra="forbid")

    absent_score: float = Field(ge=LOWEST_BAND[0], le=LOWEST_BAND[1])
    # team_approved: approved by the project team; ie_approved: formally signed off by the IE team.
    status: Literal["pending_ie_approval", "team_approved", "ie_approved"]
    note: str | None = None


class Criterion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=ID_PATTERN)
    name: str
    weight: float = Field(ge=0, le=1)
    assessment_basis: str | None = None
    evidence_sources: list[Literal["cv", "interview", "coding_exercise"]] = Field(min_length=1)
    keywords: list[str] = []
    scoring_rules: list[ScoringRule] = Field(min_length=1)
    missing_data_policy: str | None = None
    absence_policy: AbsencePolicy | None = None
    note: str | None = None

    @field_validator("scoring_rules")
    @classmethod
    def rules_use_standard_bands(cls, rules: list[ScoringRule]) -> list[ScoringRule]:
        ordered = sorted(rules, key=lambda r: r.range[0])
        if tuple(r.range for r in ordered) != STANDARD_BANDS:
            raise ValueError(f"scoring_rules must use exactly the standard bands {list(STANDARD_BANDS)}")
        return ordered

    @model_validator(mode="after")
    def absence_only_for_cv(self) -> "Criterion":
        # Absence can only be confirmed by looking at the CV; it never applies to interview evidence.
        if self.absence_policy and self.evidence_sources != ["cv"]:
            raise ValueError(f"Criterion '{self.id}': absence_policy is only allowed for CV-only criteria")
        return self


class ExcludedCriterion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    reason: str = Field(min_length=1)


class Governance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_support_only: Literal[True]
    human_review_required: Literal[True]
    weights_must_sum_to: Literal[1.0] = 1.0
    final_score_rule: str = Field(min_length=1)


class ComponentRubric(BaseModel):
    """Shape of rubrics/<component>_rubric.json."""
    model_config = ConfigDict(extra="forbid")

    rubric_id: str
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    component: str = Field(pattern=ID_PATTERN)
    owner: str
    description: str | None = None
    criteria: list[Criterion] = Field(min_length=1)

    @model_validator(mode="after")
    def check(self) -> "ComponentRubric":
        ids = [c.id for c in self.criteria]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate criterion ids")
        check_weight_sum([c.weight for c in self.criteria], f"Criterion weights of '{self.component}'")
        allowed = COMPONENT_SOURCES.get(self.component, frozenset({self.component}))
        for c in self.criteria:
            if not set(c.evidence_sources) <= allowed:
                raise ValueError(f"Criterion '{c.id}' uses evidence {c.evidence_sources}; "
                                 f"component '{self.component}' may only use {sorted(allowed)}")
        return self


class ComponentRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=ID_PATTERN)
    name: str
    weight: float = Field(ge=0, le=1)
    rubric: str = Field(pattern=r"^[\w.-]+\.json$")
    required_for_final: bool = True


class ScoringModelFile(BaseModel):
    """Shape of rubrics/scoring_model.json."""
    model_config = ConfigDict(extra="forbid")

    model_id: str
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    role: str
    owner: str
    description: str | None = None
    components: list[ComponentRef] = Field(min_length=1)
    excluded_criteria: list[ExcludedCriterion]
    governance: Governance

    @model_validator(mode="after")
    def check(self) -> "ScoringModelFile":
        ids = [c.id for c in self.components]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate component ids")
        if not any(c.required_for_final for c in self.components):
            raise ValueError("At least one component must be required for the final score")
        check_weight_sum([c.weight for c in self.components], "Component weights")
        missing = REQUIRED_EXCLUSIONS - {e.id for e in self.excluded_criteria}
        if missing:
            raise ValueError(f"Required excluded_criteria missing: {sorted(missing)}")
        return self


class Component(BaseModel):
    id: str
    name: str
    weight: float
    required_for_final: bool
    rubric_id: str
    rubric_version: str
    criteria: list[Criterion]


class ScoringModelDefinition(BaseModel):
    """Validated, combined model used by the scoring engine and stored in RubricConfig."""
    model_id: str
    version: str
    role: str
    owner: str
    description: str | None = None
    components: list[Component]
    excluded_criteria: list[ExcludedCriterion]
    governance: Governance

    @model_validator(mode="after")
    def check(self) -> "ScoringModelDefinition":
        ids = [c.id for comp in self.components for c in comp.criteria]
        if len(set(ids)) != len(ids):
            raise ValueError("Criterion ids must be unique across components")
        clash = {e.id for e in self.excluded_criteria}.intersection(ids)
        if clash:
            raise ValueError(f"Excluded criteria used as scoring criteria: {sorted(clash)}")
        return self


class RubricRead(BaseModel):
    id: UUID
    model_key: str
    job_role_title: str
    version: str
    components: list[Component]
    excluded_criteria: list[ExcludedCriterion]
    governance: Governance
    approved_by: str
    is_active: bool
    created_at: datetime
    change_reason: str | None = None        # reason given for a weight change (audit log)


class RubricWeightsUpdate(BaseModel):
    """PUT /rubrics/active body (implemented in feat/scoring-rubric; IE/Admin role only)."""
    component_weights: dict[str, float] | None = None
    weights: dict[str, dict[str, float]] | None = None
    reason: str = Field(min_length=15)

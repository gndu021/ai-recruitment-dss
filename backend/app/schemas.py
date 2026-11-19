from pydantic import BaseModel, Field


class CandidateCreate(BaseModel):
    name: str
    cv_text: str
    interview_text: str | None = None


class ScoreRequest(BaseModel):
    candidate_id: int | None = None
    ratings: dict[str, float | None] | None = Field(
        default=None, description="criterion_id -> 0-100 rating (null = not_verified)")
    weights: dict[str, float] | None = Field(default=None, description="Optional weight override; must sum to 1")

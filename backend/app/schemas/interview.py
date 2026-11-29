"""Interview analyzer output contract (InterviewAnalysis)."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TranscriptSegment(BaseModel):
    start_sec: float = Field(ge=0)
    end_sec: float | None = Field(default=None, ge=0)
    speaker: str
    text: str
    asr_confidence: float | None = Field(default=None, ge=0, le=1)
    # "transcript": speaker given in a text transcript; "heuristic": inferred from pauses/questions
    # after Whisper (turns.py) and correctable by the reviewer.
    speaker_source: Literal["transcript", "heuristic"] | None = None
    uncertainty_reasons: list[str] = []


class RubricObservation(BaseModel):
    question_id: str | None = None
    criterion_id: str
    timestamp_start: float = Field(ge=0)
    timestamp_end: float | None = Field(default=None, ge=0)
    observation: str
    evidence_quote: str = Field(min_length=1)
    matched_keywords: list[str] = []
    uncertainty_flag: bool
    uncertainty_reasons: list[str] = []
    requires_human_review: Literal[True] = True


class InterviewAnalysisData(BaseModel):
    transcript_segments: list[TranscriptSegment]
    rubric_observations: list[RubricObservation]
    decision_support_only: Literal[True] = True


class InterviewAnalysisRead(InterviewAnalysisData):
    model_config = ConfigDict(from_attributes=True)

    created_at: datetime

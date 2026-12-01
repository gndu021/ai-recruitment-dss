from uuid import UUID

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Candidate, CandidateStatus, RubricConfig


def get_active_rubric(db: Session = Depends(get_db)) -> RubricConfig:
    rubric = db.scalar(select(RubricConfig).where(RubricConfig.is_active.is_(True)))
    if rubric is None:
        raise HTTPException(503, "No active scoring model configured")
    return rubric


def get_candidate(candidate_id: UUID, db: Session = Depends(get_db)) -> Candidate:
    candidate = db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(404, "Candidate not found")
    return candidate


def get_writable_candidate(candidate: Candidate = Depends(get_candidate)) -> Candidate:
    """Candidate whose data still exists. Erased candidates (KVKK) are read-only tombstones: 410."""
    if candidate.status == CandidateStatus.erased:
        raise HTTPException(410, f"Candidate {candidate.anonymized_code} data was erased; nothing can be added")
    return candidate


def model_as_dict(rubric: RubricConfig) -> dict:
    """Scoring-engine view of the stored scoring model."""
    return {"version": rubric.version, "components": rubric.components,
            "excluded_criteria": rubric.excluded_criteria}


def not_implemented(owner_branch: str):
    raise HTTPException(501, f"Not implemented yet - owned by {owner_branch}")

"""Reviewer study: a participant works through the candidates assigned to them (`python -m app.trial plan`).

Thin router: who may see what, timing and persistence. Scores come from the scoring engine; the
study design (assignment, counterbalancing) lives in app/trial.py and the analysis in
evaluation/trial_analysis.py.
"""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ... import audit
from ...auth import reviewer
from ...database import get_db
from ...models import RubricConfig, TrialSession, User, utcnow
from ...schemas.candidate import CandidateDetail
from ...schemas.trial import TrialSessionSummary, TrialSessionView, TrialSubmit
from ..deps import model_as_dict
from .scoring import run_engine

router = APIRouter()


def _status(s: TrialSession) -> str:
    return "submitted" if s.submitted_at else "in_progress" if s.started_at else "not_started"


def _summary(s: TrialSession) -> TrialSessionSummary:
    return TrialSessionSummary(id=s.id, position=s.position, condition=s.condition,
                               anonymized_code=s.candidate.anonymized_code, status=_status(s),
                               started_at=s.started_at, submitted_at=s.submitted_at)


def _own_session(session_id: UUID, db: Session, user: User) -> TrialSession:
    s = db.get(TrialSession, session_id)
    if s is None or s.participant_id != user.id:
        raise HTTPException(404, "Trial session not found")
    return s


def _aware(t: datetime) -> datetime:
    """SQLite returns naive datetimes; they are stored in UTC."""
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _actor(user: User) -> dict:
    return {"actor": user.username, "actor_role": user.role.value}


@router.get("/sessions", response_model=list[TrialSessionSummary])
def my_sessions(db: Session = Depends(get_db), user: User = Depends(reviewer)):
    """The calling participant's sessions in the planned order."""
    rows = db.scalars(select(TrialSession).where(TrialSession.participant_id == user.id)
                      .order_by(TrialSession.position)).all()
    return [_summary(s) for s in rows]


@router.get("/sessions/{session_id}", response_model=TrialSessionView)
def session_view(session_id: UUID, db: Session = Depends(get_db), user: User = Depends(reviewer)):
    """Candidate material for one session, filtered by condition. Nothing is shown before start."""
    s = _own_session(session_id, db, user)
    detail = CandidateDetail.model_validate(s.candidate)
    detail.has_interview_media = bool(s.candidate.interview_media_path)
    detail.evaluation = None                       # never show the stored evaluation to a participant
    if s.started_at is None:
        detail.cv_text = None
        detail.extracted_profile = None
        detail.interview_analysis = None
        detail.has_interview_media = False
    elif s.condition == "unassisted":
        detail.extracted_profile = None            # raw CV text and the recording only
        detail.interview_analysis = None
    return TrialSessionView(**_summary(s).model_dump(), candidate=detail)


@router.post("/sessions/{session_id}/start", response_model=TrialSessionSummary)
def start_session(session_id: UUID, db: Session = Depends(get_db), user: User = Depends(reviewer)):
    """Starts the clock. Idempotent: a second call keeps the first start time."""
    s = _own_session(session_id, db, user)
    if s.submitted_at:
        raise HTTPException(409, "Session already submitted")
    if s.started_at is None:
        s.started_at = utcnow()
        audit.record(db, entity_type="trial_session", entity_id=s.id, action="trial_started", **_actor(user),
                     after={"condition": s.condition, "position": s.position,
                            "candidate": s.candidate.anonymized_code})
        db.commit()
        db.refresh(s)
    return _summary(s)


@router.post("/sessions/{session_id}/submit", response_model=TrialSessionSummary)
def submit_session(session_id: UUID, body: TrialSubmit, db: Session = Depends(get_db),
                   user: User = Depends(reviewer)):
    """Stores the participant's ratings and the review time. Every required component must be rated
    (a criterion may be null = not verified). The candidate's real evaluation is not touched."""
    s = _own_session(session_id, db, user)
    if s.started_at is None:
        raise HTTPException(409, "Start the session before submitting")
    if s.submitted_at:
        raise HTTPException(409, "Session already submitted")
    rubric = db.get(RubricConfig, s.rubric_id)
    required = {c["id"] for c in model_as_dict(rubric)["components"] if c.get("required_for_final", True)}
    missing = sorted(required - set(body.ratings))
    if missing:
        raise HTTPException(422, f"Rate every required component: missing {missing}")
    result = run_engine(rubric, body.ratings)
    s.ratings = body.ratings
    s.result = {"total_indicative_score": result["total_indicative_score"], "final_status": result["final_status"],
                "components": {c["component_id"]: c["score"] for c in result["components"]},
                "model_version": result["model_version"]}
    s.submitted_at = utcnow()
    s.duration_sec = round((_aware(s.submitted_at) - _aware(s.started_at)).total_seconds(), 1)
    audit.record(db, entity_type="trial_session", entity_id=s.id, action="trial_submitted", **_actor(user),
                 after={"condition": s.condition, "position": s.position, "candidate": s.candidate.anonymized_code,
                        "duration_sec": s.duration_sec, "total_indicative_score": s.result["total_indicative_score"]})
    db.commit()
    db.refresh(s)
    return _summary(s)

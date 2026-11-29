from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import audit
from ...database import get_db
from ...models import Candidate, CandidateStatus, EvaluationScore, RubricConfig
from ...schemas.candidate import CandidateCreate, CandidateDetail, CandidateRead
from ...schemas.evaluation import EvaluationRead, OverrideRequest, ScoreRequest
from ..deps import get_active_rubric, get_candidate, not_implemented
from .scoring import component_payload, run_engine

router = APIRouter()


def _final_status(components: list[dict], complete: bool) -> str:
    if complete:
        return "complete"
    missing = any(c["status"] == "missing" and c["required_for_final"] for c in components)
    return "missing_component" if missing else "incomplete"


def _evaluation_read(ev: EvaluationScore) -> EvaluationRead:
    components = [{**summary, "criterion_scores": [c for c in ev.criterion_scores
                                                   if c["component_id"] == summary["component_id"]]}
                  for summary in ev.component_scores]
    return EvaluationRead(
        candidate_id=ev.candidate_id, rubric_id=ev.rubric_id, model_version=ev.rubric.version,
        total_indicative_score=ev.total_indicative_score, final_status=_final_status(components, ev.complete),
        complete=ev.complete,
        missing_components=[c["component_id"] for c in components
                            if c["status"] == "missing" and c["required_for_final"]],
        components=components, reviewer_override_reason=ev.reviewer_override_reason, updated_at=ev.updated_at)


def _latest_evaluation(candidate: Candidate) -> EvaluationScore | None:
    return max(candidate.evaluations, key=lambda e: e.updated_at, default=None)


@router.get("", response_model=list[CandidateRead])
def list_candidates(db: Session = Depends(get_db)):
    return db.scalars(select(Candidate).order_by(Candidate.anonymized_code)).all()


@router.post("", response_model=CandidateRead, status_code=201)
def create_candidate(body: CandidateCreate, db: Session = Depends(get_db)):
    code = body.anonymized_code
    if code is None:
        code = f"CAND-{(db.scalar(select(func.count(Candidate.id))) or 0) + 1:03d}"
    if db.scalar(select(Candidate).where(Candidate.anonymized_code == code)):
        raise HTTPException(409, f"anonymized_code {code} already exists")
    candidate = Candidate(anonymized_code=code, consent_verified=body.consent_verified, cv_text=body.cv_text)
    db.add(candidate)
    db.flush()
    audit.record(db, entity_type="candidate", entity_id=candidate.id, action="candidate_created",
                 after={"anonymized_code": code, "consent_verified": True})
    db.commit()
    db.refresh(candidate)
    return candidate


@router.get("/{candidate_id}", response_model=CandidateDetail)
def get_candidate_detail(candidate: Candidate = Depends(get_candidate)):
    detail = CandidateDetail.model_validate(candidate)
    ev = _latest_evaluation(candidate)
    detail.evaluation = _evaluation_read(ev) if ev else None
    return detail


@router.get("/{candidate_id}/evaluation", response_model=EvaluationRead)
def get_evaluation(candidate: Candidate = Depends(get_candidate)):
    ev = _latest_evaluation(candidate)
    if ev is None:
        raise HTTPException(404, "Candidate has not been scored yet")
    return _evaluation_read(ev)


@router.post("/{candidate_id}/parse-cv", response_model=CandidateDetail)
def parse_cv_endpoint(candidate: Candidate = Depends(get_candidate)):
    """Upload CV (PDF/TXT), extract locally, LLM structured output, verify snippets."""
    not_implemented("feat/cv-extraction")


@router.post("/{candidate_id}/analyze-interview", response_model=CandidateDetail)
def analyze_interview_endpoint(candidate: Candidate = Depends(get_candidate)):
    """Upload recording, ffmpeg -> Whisper, rubric observations with timestamps."""
    not_implemented("feat/interview-analysis")


@router.post("/{candidate_id}/score", response_model=EvaluationRead)
def score(body: ScoreRequest, candidate: Candidate = Depends(get_candidate),
          rubric: RubricConfig = Depends(get_active_rubric), db: Session = Depends(get_db)):
    """Run the deterministic two-stage engine on reviewer-confirmed ratings and persist the breakdown.
    Components left out of `ratings` (e.g. no interview yet) are 'missing': no final score."""
    result = run_engine(rubric, body.ratings)

    ev = db.scalar(select(EvaluationScore).where(EvaluationScore.candidate_id == candidate.id,
                                                  EvaluationScore.rubric_id == rubric.id))
    previous_ai = ({(c["component_id"], c["criterion_id"]): c.get("ai_suggested_score")
                    for c in ev.criterion_scores} if ev else {})
    before = {"total_indicative_score": ev.total_indicative_score} if ev else None
    components = component_payload(result, previous_ai)
    if ev is None:
        ev = EvaluationScore(candidate_id=candidate.id, rubric_id=rubric.id)
        db.add(ev)
    ev.criterion_scores = [c for comp in components for c in comp["criterion_scores"]]
    ev.component_scores = [{k: v for k, v in comp.items() if k != "criterion_scores"} for comp in components]
    ev.total_indicative_score = result["total_indicative_score"]
    ev.complete = result["complete"]
    candidate.status = CandidateStatus.scored
    db.flush()
    audit.record(db, entity_type="evaluation", entity_id=ev.id, action="score_computed", before=before,
                 after={"total_indicative_score": ev.total_indicative_score, "final_status": result["final_status"],
                        "component_scores": {c["component_id"]: c["score"] for c in components},
                        "model_version": rubric.version})
    db.commit()
    db.refresh(ev)
    return _evaluation_read(ev)


@router.patch("/{candidate_id}/override", response_model=EvaluationRead)
def override(body: OverrideRequest, candidate: Candidate = Depends(get_candidate)):
    """Reviewer edits extracted fields / overrides a criterion score with an audit reason."""
    not_implemented("feat/scoring-rubric")

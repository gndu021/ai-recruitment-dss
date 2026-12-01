from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...auth import ie_admin, reader
from ...database import get_db
from ...models import EvaluationScore, RubricConfig, User
from ...modules.scoring_engine import CONFIRMED_ABSENT, ScoringError, score_model
from ...schemas.evaluation import (EvaluationRead, SensitivityRequest, SensitivityResult, SensitivityRow,
                                   SimulateRequest)
from ..deps import get_active_rubric, model_as_dict

router = APIRouter()


def component_payload(result: dict, previous_ai: dict | None = None) -> list[dict]:
    previous_ai = previous_ai or {}
    return [{
        "component_id": c["component_id"], "weight": c["weight"], "required_for_final": c["required_for_final"],
        "score": c["score"], "status": c["status"], "not_verified_criteria": c["not_verified_criteria"],
        "criterion_scores": [{
            "criterion_id": b["criterion_id"], "component_id": b["component_id"], "weight": b["weight"],
            "human_final_score": b["score"], "weighted_contribution": b["weighted_contribution"],
            "status": b["status"], "evidence": b["evidence"],
            "absence_rule_status": b.get("absence_rule_status"),
            "ai_suggested_score": previous_ai.get((b["component_id"], b["criterion_id"])),
        } for b in c["breakdown"]],
    } for c in result["components"]]


def to_evaluation(result: dict, components: list[dict], **extra) -> EvaluationRead:
    return EvaluationRead(model_version=result["model_version"],
                          total_indicative_score=result["total_indicative_score"],
                          final_status=result["final_status"], complete=result["complete"],
                          missing_components=result["missing_components"], components=components, **extra)


def rating_value(c: dict):
    """Reviewer input behind a stored criterion score: a number, None or CONFIRMED_ABSENT."""
    return CONFIRMED_ABSENT if c.get("status") == "confirmed_absent" else c["human_final_score"]


def stored_ratings(ev: EvaluationScore, include: set[str] = frozenset()) -> dict[str, dict]:
    """Reviewer-confirmed ratings of an evaluation, in engine input form. Components that were
    never assessed stay out (unless listed in `include`)."""
    status = {c["component_id"]: c["status"] for c in ev.component_scores}
    ratings: dict[str, dict] = {}
    for c in ev.criterion_scores:
        if status.get(c["component_id"]) == "missing" and c["component_id"] not in include:
            continue
        ratings.setdefault(c["component_id"], {})[c["criterion_id"]] = {
            "score": rating_value(c), "evidence": c.get("evidence", [])}
    return ratings


def _ranks(scores: dict) -> dict:
    """Dense rank (1 = highest) of complete final scores; incomplete candidates get no rank."""
    ordered = sorted({s for s in scores.values() if s is not None}, reverse=True)
    return {k: (ordered.index(s) + 1 if s is not None else None) for k, s in scores.items()}


def run_engine(rubric: RubricConfig, ratings: dict, weights=None, component_weights=None) -> dict:
    try:
        return score_model(model_as_dict(rubric), ratings, weights, component_weights)
    except ScoringError as e:
        raise HTTPException(422, str(e))


@router.post("/simulate", response_model=EvaluationRead)
def simulate(body: SimulateRequest, rubric: RubricConfig = Depends(get_active_rubric),
             _: User | None = Depends(reader)):
    """Stateless what-if scoring for the live weight-sensitivity sliders. Nothing is persisted."""
    result = run_engine(rubric, body.ratings, body.weights, body.component_weights)
    return to_evaluation(result, component_payload(result), rubric_id=rubric.id)


@router.post("/sensitivity", response_model=SensitivityResult)
def sensitivity(body: SensitivityRequest, rubric: RubricConfig = Depends(get_active_rubric),
                db: Session = Depends(get_db), _: User = Depends(ie_admin)):
    """IE sensitivity check: re-run the engine on every stored evaluation of the active model
    with candidate weights. Read-only; nothing is stored. Ranks are shown to the IE team only."""
    evaluations = db.scalars(select(EvaluationScore).where(EvaluationScore.rubric_id == rubric.id)).all()
    rows, now, new = [], {}, {}
    for ev in evaluations:
        result = run_engine(rubric, stored_ratings(ev), body.weights, body.component_weights)
        now[ev.id], new[ev.id] = ev.total_indicative_score, result["total_indicative_score"]
        rows.append((ev, result))
    r_now, r_new = _ranks(now), _ranks(new)
    out = [SensitivityRow(candidate_id=ev.candidate_id, anonymized_code=ev.candidate.anonymized_code,
                          current_score=now[ev.id], new_score=new[ev.id], final_status=result["final_status"],
                          current_rank=r_now[ev.id], new_rank=r_new[ev.id]) for ev, result in rows]
    out.sort(key=lambda r: (r.new_score is None, -(r.new_score or 0), r.anonymized_code))
    stale = db.scalar(select(EvaluationScore.id).where(EvaluationScore.rubric_id != rubric.id).limit(1)) is not None
    return SensitivityResult(model_version=rubric.version, rows=out, other_versions_exist=stale)

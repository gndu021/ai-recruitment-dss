from fastapi import APIRouter, Depends, HTTPException

from ...models import RubricConfig
from ...modules.scoring_engine import ScoringError, score_candidate
from ...schemas.evaluation import EvaluationRead, SimulateRequest
from ..deps import get_active_rubric, rubric_as_dict

router = APIRouter()


def to_evaluation(result: dict, **extra) -> EvaluationRead:
    scores = [{"criterion_id": b["criterion_id"], "weight": b["weight"],
               "human_final_score": b["score"], "weighted_contribution": b["weighted_contribution"],
               "status": b["status"], "evidence": b["evidence"]} for b in result["breakdown"]]
    return EvaluationRead(rubric_version=result["rubric_version"],
                          total_indicative_score=result["total_indicative_score"],
                          complete=result["complete"], not_verified_criteria=result["not_verified_criteria"],
                          criterion_scores=scores, **extra)


@router.post("/simulate", response_model=EvaluationRead)
def simulate(body: SimulateRequest, rubric: RubricConfig = Depends(get_active_rubric)):
    """Stateless what-if scoring for the live weight-sensitivity sliders. Nothing is persisted."""
    try:
        result = score_candidate(rubric_as_dict(rubric), body.ratings, body.weights)
    except ScoringError as e:
        raise HTTPException(422, str(e))
    return to_evaluation(result, rubric_id=rubric.id)

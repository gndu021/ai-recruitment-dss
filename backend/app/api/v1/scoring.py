from fastapi import APIRouter, Depends, HTTPException

from ...auth import reader
from ...models import RubricConfig, User
from ...modules.scoring_engine import ScoringError, score_model
from ...schemas.evaluation import EvaluationRead, SimulateRequest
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
            "ai_suggested_score": previous_ai.get((b["component_id"], b["criterion_id"])),
        } for b in c["breakdown"]],
    } for c in result["components"]]


def to_evaluation(result: dict, components: list[dict], **extra) -> EvaluationRead:
    return EvaluationRead(model_version=result["model_version"],
                          total_indicative_score=result["total_indicative_score"],
                          final_status=result["final_status"], complete=result["complete"],
                          missing_components=result["missing_components"], components=components, **extra)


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

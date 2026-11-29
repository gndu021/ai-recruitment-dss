from fastapi import APIRouter, Depends

from ...models import RubricConfig
from ...schemas.rubric import RubricRead, RubricWeightsUpdate
from ..deps import get_active_rubric, not_implemented

router = APIRouter()


def to_read(rubric: RubricConfig) -> RubricRead:
    return RubricRead(id=rubric.id, model_key=rubric.rubric_key, job_role_title=rubric.job_role.title,
                      version=rubric.version, components=rubric.components,
                      excluded_criteria=rubric.excluded_criteria, governance=rubric.governance,
                      approved_by=rubric.approved_by, is_active=rubric.is_active,
                      created_at=rubric.created_at)


@router.get("/active", response_model=RubricRead)
def get_active(rubric: RubricConfig = Depends(get_active_rubric)):
    """Active scoring model: components (CV, interview) with weights and criteria."""
    return to_read(rubric)


@router.put("/active", response_model=RubricRead, status_code=200)
def update_active(body: RubricWeightsUpdate):
    """Validate weights, create a new model version, log approver. IE/Admin only."""
    not_implemented("feat/scoring-rubric")

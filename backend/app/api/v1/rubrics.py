import copy

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ... import audit
from ...auth import ie_admin, reader
from ...database import get_db
from ...models import AuditLog, RubricConfig, User
from ...modules.scoring_engine import ScoringError, check_weights, flatten_criteria
from ...schemas.rubric import RubricRead, RubricWeightsUpdate
from ..deps import get_active_rubric

router = APIRouter()


def to_read(rubric: RubricConfig) -> RubricRead:
    return RubricRead(id=rubric.id, model_key=rubric.rubric_key, job_role_title=rubric.job_role.title,
                      version=rubric.version, components=rubric.components,
                      excluded_criteria=rubric.excluded_criteria, governance=rubric.governance,
                      approved_by=rubric.approved_by, is_active=rubric.is_active,
                      created_at=rubric.created_at)


def _weights(components: list[dict]) -> dict:
    return {"component_weights": {c["id"]: c["weight"] for c in components},
            "weights": {c["id"]: {k["id"]: k["weight"] for k in c["criteria"]} for c in components}}


@router.get("/active", response_model=RubricRead)
def get_active(rubric: RubricConfig = Depends(get_active_rubric), _: User | None = Depends(reader)):
    """Active scoring model: components (CV, interview) with weights and criteria."""
    return to_read(rubric)


@router.get("", response_model=list[RubricRead])
def history(db: Session = Depends(get_db), _: User | None = Depends(reader)):
    """Every scoring model version ever activated (newest first) with the reason for each weight
    change; old versions are kept for audit."""
    reasons = {row.entity_id: row.reason for row in db.scalars(
        select(AuditLog).where(AuditLog.action == "rubric_weights_updated"))}
    return [to_read(r).model_copy(update={"change_reason": reasons.get(str(r.id))})
            for r in db.scalars(select(RubricConfig).order_by(RubricConfig.created_at.desc()))]


@router.put("/active", response_model=RubricRead)
def update_active(body: RubricWeightsUpdate, rubric: RubricConfig = Depends(get_active_rubric),
                  db: Session = Depends(get_db), user: User = Depends(ie_admin)):
    """IE/Admin only. Change component and/or criterion weights. Criteria, bands, exclusions and
    governance stay as approved in /rubrics. Creates and activates a new version
    `<file version>+w<n>`; existing evaluations keep pointing at the version they were scored with."""
    if body.component_weights is None and not body.weights:
        raise HTTPException(422, "Send component_weights and/or weights")
    components = copy.deepcopy(rubric.components)
    by_id = {c["id"]: c for c in components}
    try:
        if body.component_weights is not None:
            if set(body.component_weights) != set(by_id):
                raise ScoringError(f"component_weights must cover exactly {sorted(by_id)}")
            check_weights(body.component_weights, "Component weights")
            for cid, w in body.component_weights.items():
                if w == 0 and by_id[cid]["required_for_final"]:
                    raise ScoringError(f"Required component '{cid}' cannot have weight 0")
                by_id[cid]["weight"] = w
        for cid, crit_weights in (body.weights or {}).items():
            if cid not in by_id:
                raise ScoringError(f"Unknown component '{cid}'")
            criteria = {c["id"]: c for c in by_id[cid]["criteria"]}
            if set(crit_weights) != set(criteria):
                raise ScoringError(f"weights.{cid} must cover exactly {sorted(criteria)}")
            check_weights(crit_weights, f"Criterion weights of '{cid}'")
            for crit, w in crit_weights.items():
                criteria[crit]["weight"] = w
    except ScoringError as e:
        raise HTTPException(422, str(e)) from e
    before, after = _weights(rubric.components), _weights(components)
    if before == after:
        raise HTTPException(422, "Weights are unchanged")

    base = rubric.version.split("+")[0]
    siblings = db.scalars(select(RubricConfig.version).where(RubricConfig.rubric_key == rubric.rubric_key,
                                                              RubricConfig.version.like(f"{base}+w%"))).all()
    version = f"{base}+w{len(siblings) + 1}"
    new = RubricConfig(job_role_id=rubric.job_role_id, rubric_key=rubric.rubric_key, version=version,
                       criteria=flatten_criteria({"components": components}), components=components,
                       excluded_criteria=rubric.excluded_criteria, governance=rubric.governance,
                       approved_by=user.username, is_active=True)
    rubric.is_active = False
    db.add(new)
    db.flush()
    audit.record(db, entity_type="rubric", entity_id=new.id, action="rubric_weights_updated", reason=body.reason,
                 actor=user.username, actor_role=user.role.value,
                 before={"version": rubric.version, **before}, after={"version": version, **after})
    db.commit()
    db.refresh(new)
    return to_read(new)

"""Deterministic two-stage weighted-sum scoring.

    S_ik = sum_j(w_kj * r_ikj)        component score (e.g. CV, interview), r in [0, 100], sum_j w_kj = 1
    S_i  = sum_k(W_k * S_ik)          final score, sum_k W_k = 1

Criteria without a rating are 'not_verified': they are NOT counted as zero and their
component is flagged incomplete. Only where the rubric gives a criterion an `absence_policy`
may a reviewer rate it CONFIRMED_ABSENT ("checked the CV: this section is not there"); the
engine then uses the rubric's `absent_score` and marks the criterion 'confirmed_absent'.
A final score is produced only when every required component is complete (otherwise e.g. a
CV-only pre-evaluation is shown). Optional
components (required_for_final = false) count only when complete; the final score is then
renormalised over the components present. Excluded (non job-related) criteria are rejected.
"""
import json
from pathlib import Path

from pydantic import ValidationError

from ...schemas.rubric import (WEIGHT_TOLERANCE, ComponentRubric, ScoringModelDefinition,
                               ScoringModelFile)


CONFIRMED_ABSENT = "confirmed_absent"


class ScoringError(ValueError):
    pass


def build_scoring_model(model_file: dict, rubrics: dict[str, dict]) -> dict:
    """Validate scoring_model.json content plus its component rubric files (by file name)."""
    try:
        model = ScoringModelFile.model_validate(model_file)
        components = []
        for ref in model.components:
            if ref.rubric not in rubrics:
                raise ScoringError(f"Component '{ref.id}': rubric file {ref.rubric} not found")
            rubric = ComponentRubric.model_validate(rubrics[ref.rubric])
            if rubric.component != ref.id:
                raise ScoringError(f"{ref.rubric} is for component '{rubric.component}', not '{ref.id}'")
            components.append({"id": ref.id, "name": ref.name, "weight": ref.weight,
                               "required_for_final": ref.required_for_final, "rubric_id": rubric.rubric_id,
                               "rubric_version": rubric.version, "criteria": rubric.model_dump()["criteria"]})
        data = model.model_dump(exclude={"components"})
        return ScoringModelDefinition.model_validate({**data, "components": components}).model_dump()
    except ValidationError as e:
        raise ScoringError(f"Invalid scoring model: {e}") from e


def load_scoring_model(path) -> dict:
    path = Path(path)
    model_file = json.loads(path.read_text(encoding="utf-8"))
    rubrics = {}
    for ref in model_file.get("components", []):
        rubric_path = path.parent / ref.get("rubric", "")
        if rubric_path.is_file():
            rubrics[ref["rubric"]] = json.loads(rubric_path.read_text(encoding="utf-8"))
    return build_scoring_model(model_file, rubrics)


def flatten_criteria(model: dict) -> list[dict]:
    """All criteria with their component id (used by analyzers and storage)."""
    return [{**c, "component": comp["id"]} for comp in model["components"] for c in comp["criteria"]]


def check_weights(weights: dict, what: str = "Weights") -> None:
    if any(w < 0 for w in weights.values()):
        raise ScoringError(f"{what} must be non-negative")
    total = sum(weights.values())
    if abs(total - 1.0) > WEIGHT_TOLERANCE:
        raise ScoringError(f"{what} must sum to 1.0 (got {total:.6f})")


def _unpack(entry):
    if isinstance(entry, dict):
        return entry.get("score"), entry.get("evidence", [])
    return entry, []


def score_component(component: dict, ratings: dict | None, excluded: set[str],
                    weights: dict | None = None) -> dict:
    """ratings None => component not assessed yet ('missing')."""
    cid = component["id"]
    known = [c["id"] for c in component["criteria"]]
    policies = {c["id"]: c.get("absence_policy") for c in component["criteria"]}
    if weights is None:
        weights = {c["id"]: c["weight"] for c in component["criteria"]}
    if set(weights) != set(known):
        raise ScoringError(f"Weights for '{cid}' must cover exactly its criteria")
    check_weights(weights, f"Criterion weights of '{cid}'")
    for crit in ratings or {}:
        if crit in excluded:
            raise ScoringError(f"Criterion '{crit}' is excluded from scoring")
        if crit not in known:
            raise ScoringError(f"Unknown criterion '{crit}' for component '{cid}'")

    breakdown, total, unverified = [], 0.0, []
    for crit in known:
        score, evidence = _unpack((ratings or {}).get(crit))
        w = weights[crit]
        status, extra = "scored", {}
        if score == CONFIRMED_ABSENT:
            policy = policies[crit]
            if not policy:
                raise ScoringError(f"Criterion '{crit}' does not allow a confirmed absence (no absence_policy)")
            score, status = policy["absent_score"], "confirmed_absent"
            extra = {"absence_rule_status": policy["status"]}
        if score is None:
            unverified.append(crit)
            breakdown.append({"criterion_id": crit, "component_id": cid, "weight": w, "score": None,
                              "weighted_contribution": None, "status": "not_verified", "evidence": evidence})
            continue
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 100:
            raise ScoringError(f"Score for '{crit}' must be within 0-100 (got {score})")
        contribution = w * score
        total += contribution
        breakdown.append({"criterion_id": crit, "component_id": cid, "weight": w, "score": score,
                          "weighted_contribution": round(contribution, 4), "status": status, "evidence": evidence,
                          **extra})
    status = "missing" if ratings is None else ("complete" if not unverified else "incomplete")
    return {"component_id": cid, "required_for_final": component["required_for_final"],
            "score": None if ratings is None else round(total, 2), "status": status,
            "not_verified_criteria": unverified, "breakdown": breakdown}


def score_model(model: dict, ratings: dict[str, dict], weights: dict[str, dict] | None = None,
                component_weights: dict[str, float] | None = None) -> dict:
    """ratings: {component_id: {criterion_id: score | None | {"score", "evidence"}}}.
    A component missing from `ratings` has not been assessed yet."""
    comps = {c["id"]: c for c in model["components"]}
    excluded = {e["id"] for e in model.get("excluded_criteria", [])}
    unknown = set(ratings) - set(comps)
    if unknown:
        raise ScoringError(f"Unknown component(s): {sorted(unknown)}")
    cw = component_weights or {cid: c["weight"] for cid, c in comps.items()}
    if set(cw) != set(comps):
        raise ScoringError("Component weights must cover exactly the model components")
    check_weights(cw, "Component weights")
    unknown_w = set(weights or {}) - set(comps)
    if unknown_w:
        raise ScoringError(f"Weights given for unknown component(s): {sorted(unknown_w)}")

    results = []
    for cid, comp in comps.items():
        res = score_component(comp, ratings.get(cid), excluded, (weights or {}).get(cid))
        results.append({**res, "weight": cw[cid]})

    required = [r for r in results if r["required_for_final"]]
    complete = all(r["status"] == "complete" for r in required)
    total = None
    if complete:
        counted = [r for r in results if r["status"] == "complete"]
        weight_sum = sum(r["weight"] for r in counted)
        total = round(sum(r["weight"] * r["score"] for r in counted) / weight_sum, 2) if weight_sum else 0.0
    missing = [r["component_id"] for r in required if r["status"] == "missing"]
    return {
        "total_indicative_score": total,
        "final_status": "complete" if complete else ("missing_component" if missing else "incomplete"),
        "complete": complete,
        "missing_components": missing,
        "components": results,
        "model_version": model.get("version"),
        "decision_support_only": True,
    }

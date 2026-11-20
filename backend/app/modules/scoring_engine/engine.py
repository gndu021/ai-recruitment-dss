"""Deterministic weighted-sum scoring: S_i = sum_j(w_j * r_ij).

r_ij in [0, 100]; w_j >= 0; sum(w_j) == 1. Excluded (non job-related) criteria are rejected.
Criteria without a rating are 'not_verified': they are NOT counted as zero and the
result is flagged complete=False for human follow-up.
"""
import json
from pathlib import Path

from pydantic import ValidationError

from ...schemas.rubric import WEIGHT_TOLERANCE, RubricDefinition


class ScoringError(ValueError):
    pass


def validate_rubric(rubric: dict) -> dict:
    try:
        return RubricDefinition.model_validate(rubric).model_dump()
    except ValidationError as e:
        raise ScoringError(f"Invalid rubric: {e}") from e


def load_rubric(path) -> dict:
    return validate_rubric(json.loads(Path(path).read_text(encoding="utf-8")))


def check_weights(weights: dict) -> None:
    if any(w < 0 for w in weights.values()):
        raise ScoringError("Weights must be non-negative")
    total = sum(weights.values())
    if abs(total - 1.0) > WEIGHT_TOLERANCE:
        raise ScoringError(f"Weights must sum to 1.0 (got {total:.6f})")


def _unpack(entry):
    if isinstance(entry, dict):
        return entry.get("score"), entry.get("evidence", [])
    return entry, []


def score_candidate(rubric: dict, ratings: dict, weights: dict | None = None) -> dict:
    """rubric: needs 'criteria', 'excluded_criteria', optional 'version'.
    ratings: {criterion_id: score | None} or {criterion_id: {"score": ..., "evidence": [...]}}.
    """
    excluded = {e["id"] for e in rubric.get("excluded_criteria", [])}
    known = [c["id"] for c in rubric["criteria"]]
    if weights is None:
        weights = {c["id"]: c["weight"] for c in rubric["criteria"]}
    if set(weights) != set(known):
        raise ScoringError("Weights must cover exactly the rubric criteria")
    check_weights(weights)
    for cid in ratings:
        if cid in excluded:
            raise ScoringError(f"Criterion '{cid}' is excluded from scoring")
        if cid not in known:
            raise ScoringError(f"Unknown criterion '{cid}'")

    breakdown, total, unverified = [], 0.0, []
    for cid in known:
        w = weights[cid]
        score, evidence = _unpack(ratings.get(cid))
        if score is None:
            unverified.append(cid)
            breakdown.append({"criterion_id": cid, "weight": w, "score": None,
                              "weighted_contribution": None, "status": "not_verified",
                              "evidence": evidence})
            continue
        if not 0 <= score <= 100:
            raise ScoringError(f"Score for '{cid}' must be within 0-100 (got {score})")
        contribution = w * score
        total += contribution
        breakdown.append({"criterion_id": cid, "weight": w, "score": score,
                          "weighted_contribution": round(contribution, 4), "status": "scored",
                          "evidence": evidence})
    return {
        "total_indicative_score": round(total, 2),
        "complete": not unverified,
        "not_verified_criteria": unverified,
        "breakdown": breakdown,
        "rubric_version": rubric.get("version"),
        "decision_support_only": True,
    }

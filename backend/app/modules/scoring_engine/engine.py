"""Deterministic weighted-sum scoring: S_i = sum_j(w_j * r_ij).

r_ij in [0, 100]; sum(w_j) == 1. Excluded (non job-related) criteria are rejected.
"""
import json
import sys
from pathlib import Path

TOL = 1e-6


class ScoringError(ValueError):
    pass


def load_rubric(path) -> dict:
    rubric = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_rubric(rubric)
    return rubric


def validate_rubric(rubric: dict) -> None:
    excluded = {e["id"] for e in rubric.get("excluded_criteria", [])}
    ids = [c["id"] for c in rubric["criteria"]]
    bad = excluded.intersection(ids)
    if bad:
        raise ScoringError(f"Excluded criteria present in rubric: {sorted(bad)}")
    if len(set(ids)) != len(ids):
        raise ScoringError("Duplicate criterion ids")
    check_weights({c["id"]: c["weight"] for c in rubric["criteria"]})


def check_weights(weights: dict) -> None:
    if any(w < 0 for w in weights.values()):
        raise ScoringError("Weights must be non-negative")
    total = sum(weights.values())
    if abs(total - 1.0) > TOL:
        raise ScoringError(f"Weights must sum to 1.0 (got {total:.6f})")


def score_candidate(rubric: dict, ratings: dict, weights: dict | None = None) -> dict:
    """ratings: {criterion_id: {"rating": float|None, "evidence": [...]}} or {id: float}.

    Criteria with rating None are 'not_verified': they are NOT scored as zero; the
    remaining weights are reported separately and the result is flagged incomplete.
    """
    excluded = {e["id"] for e in rubric.get("excluded_criteria", [])}
    known = {c["id"]: c for c in rubric["criteria"]}
    weights = weights or {cid: c["weight"] for cid, c in known.items()}
    if set(weights) != set(known):
        raise ScoringError("Weights must cover exactly the rubric criteria")
    check_weights(weights)
    for cid in ratings:
        if cid in excluded:
            raise ScoringError(f"Criterion '{cid}' is excluded from scoring")
        if cid not in known:
            raise ScoringError(f"Unknown criterion '{cid}'")

    breakdown, total, unverified = [], 0.0, []
    for cid, w in weights.items():
        entry = ratings.get(cid)
        r = entry.get("rating") if isinstance(entry, dict) else entry
        evidence = entry.get("evidence", []) if isinstance(entry, dict) else []
        if r is None:
            unverified.append(cid)
            breakdown.append({"criterion": cid, "weight": w, "rating": None,
                              "contribution": None, "status": "not_verified", "evidence": evidence})
            continue
        if not 0 <= r <= 100:
            raise ScoringError(f"Rating for '{cid}' must be within 0-100 (got {r})")
        contribution = w * r
        total += contribution
        breakdown.append({"criterion": cid, "weight": w, "rating": r,
                          "contribution": round(contribution, 4), "status": "scored", "evidence": evidence})
    return {
        "score": round(total, 2),
        "complete": not unverified,
        "not_verified_criteria": unverified,
        "breakdown": breakdown,
        "rubric_version": rubric.get("version"),
        "decision_support_only": True,
    }


if __name__ == "__main__":
    load_rubric(sys.argv[1])
    print("Rubric OK")

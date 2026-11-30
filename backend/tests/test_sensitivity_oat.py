"""OAT weight sensitivity analysis (evaluation/sensitivity_oat.py)."""
import pytest

from app import config
from app.modules.scoring_engine import load_scoring_model
from evaluation.sensitivity_oat import (DELTAS, kendall_tau_b, perturb, reference_profiles, run, spearman,
                                        summarise)

MODEL = load_scoring_model(config.SCORING_MODEL_PATH)


@pytest.mark.parametrize("delta", DELTAS)
def test_perturbation_keeps_group_sum_and_ratio(delta):
    group = {"a": 0.25, "b": 0.30, "c": 0.45}
    new = perturb(group, "a", delta)
    assert abs(sum(new.values()) - 1) < 1e-9
    assert abs(new["a"] - 0.25 * (1 + delta)) < 1e-9
    assert abs(new["b"] / new["c"] - 0.30 / 0.45) < 1e-9          # others rescaled proportionally


def test_rank_statistics():
    a = [90, 80, 70, 60]
    assert spearman(a, a) == pytest.approx(1.0) and kendall_tau_b(a, a) == 1.0
    assert spearman([], []) == 1.0
    assert spearman(a, list(reversed(a))) == pytest.approx(-1.0)
    assert kendall_tau_b(a, [90, 70, 80, 60]) == pytest.approx(4 / 6)
    from evaluation.sensitivity_oat import order_flips, ties
    assert order_flips([1, 1, 2], [1.1, 1.0, 2]) == 0          # a split tie is not a flip
    assert order_flips([3, 2, 1], [2, 3, 1]) == 1
    assert ties({"a": 1.0, "b": 1.0, "c": 2.0}) == [["a", "b"]]


def test_reference_profiles_follow_the_production_rule():
    full_a, cv_a = reference_profiles(MODEL, "A")
    full_b, _ = reference_profiles(MODEL, "B")
    assert len(full_a) == len(full_b) == 12 and len(cv_a) == 40
    res_a, res_b = run(MODEL, full_a, True, ["cv", "interview"]), run(MODEL, full_b, True, ["cv", "interview"])
    # Treatment A: candidates with not-verified criteria get no final score (never counted as zero).
    assert res_a["candidates"] < res_b["candidates"] == 12
    assert "CV-014" not in res_a["baseline"] and "CV-014" in res_b["baseline"]


def test_reference_model_is_rank_stable():
    """Provisional floor on the reference profiles; re-check with reviewer scores after the trial."""
    full, _ = reference_profiles(MODEL, "B")
    s = summarise(run(MODEL, full, True, ["cv", "interview"]))
    assert s["min_kendall_10"] >= 0.9 and s["min_kendall_20"] >= 0.8
    assert s["max_rank_shift_20"] <= 2 and s["max_order_flips_10"] <= 1


def test_db_source_runs(app_client):
    from evaluation.sensitivity_oat import db_profiles
    full, cv_only = db_profiles(MODEL)
    assert isinstance(run(MODEL, full, True, ["cv", "interview"]), dict) and isinstance(cv_only, dict)

import pytest

from app import config
from app.modules.scoring_engine import ScoringError, load_rubric, score_candidate

rubric = load_rubric(config.RUBRIC_PATH)
ALL_100 = {c["id"]: 100 for c in rubric["criteria"]}


def test_weighted_sum():
    assert score_candidate(rubric, ALL_100)["total_indicative_score"] == 100
    assert score_candidate(rubric, {**ALL_100, "coding_exercise": 0})["total_indicative_score"] == 70


def test_deterministic():
    r = {"coding_exercise": 63, "technical_interview": 71, "relevant_projects": 88,
         "cs_foundations": 55, "tech_communication": 90}
    assert len({score_candidate(rubric, r)["total_indicative_score"] for _ in range(20)}) == 1


def test_weight_override_must_be_valid():
    w = {k: 0.2 for k in ALL_100}
    assert score_candidate(rubric, ALL_100, w)["total_indicative_score"] == 100
    with pytest.raises(ScoringError):
        score_candidate(rubric, ALL_100, {k: 0.5 for k in ALL_100})
    with pytest.raises(ScoringError):
        score_candidate(rubric, ALL_100, {"coding_exercise": 1.0})


@pytest.mark.parametrize("ratings", [
    {**ALL_100, "coding_exercise": 101},
    {**ALL_100, "coding_exercise": -1},
    {**ALL_100, "accent": 50},
    {**ALL_100, "university_prestige": 90},
    {**ALL_100, "made_up": 10},
])
def test_rejects_invalid_or_excluded(ratings):
    with pytest.raises(ScoringError):
        score_candidate(rubric, ratings)


def test_not_verified_is_not_zero():
    res = score_candidate(rubric, {**ALL_100, "relevant_projects": None})
    assert res["complete"] is False
    assert res["not_verified_criteria"] == ["relevant_projects"]
    item = next(b for b in res["breakdown"] if b["criterion_id"] == "relevant_projects")
    assert item["score"] is None and item["weighted_contribution"] is None

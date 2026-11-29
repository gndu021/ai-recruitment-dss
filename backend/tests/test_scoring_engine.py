import copy

import pytest

from app import config
from app.modules.scoring_engine import ScoringError, load_scoring_model, score_model

MODEL = load_scoring_model(config.SCORING_MODEL_PATH)
CV_IDS = [c["id"] for c in MODEL["components"][0]["criteria"]]
IV_IDS = [c["id"] for c in MODEL["components"][1]["criteria"]]


def ratings(cv=100, interview=100):
    out = {}
    if cv is not None:
        out["cv"] = {c: cv for c in CV_IDS}
    if interview is not None:
        out["interview"] = {c: interview for c in IV_IDS}
    return out


def comp(res, cid):
    return next(c for c in res["components"] if c["component_id"] == cid)


def test_two_stage_weighted_sum():
    res = score_model(MODEL, ratings(cv=50, interview=100))
    assert comp(res, "cv")["score"] == 50 and comp(res, "interview")["score"] == 100
    assert res["total_indicative_score"] == 0.4 * 50 + 0.6 * 100
    assert res["final_status"] == "complete" and res["complete"] is True


def test_criterion_weights_inside_component():
    r = ratings()
    r["cv"]["projects"] = 0                    # projects weigh 0.30 inside CV
    res = score_model(MODEL, r)
    assert comp(res, "cv")["score"] == 70
    assert res["total_indicative_score"] == 0.4 * 70 + 0.6 * 100


def test_no_final_score_without_interview():
    res = score_model(MODEL, ratings(interview=None))
    assert res["total_indicative_score"] is None
    assert res["final_status"] == "missing_component" and res["missing_components"] == ["interview"]
    assert comp(res, "cv")["score"] == 100      # CV-only pre-evaluation is still shown
    assert comp(res, "interview")["status"] == "missing"


def test_not_verified_blocks_final_but_is_not_zero():
    r = ratings()
    r["cv"]["certificates"] = None
    res = score_model(MODEL, r)
    assert res["total_indicative_score"] is None and res["final_status"] == "incomplete"
    cv = comp(res, "cv")
    assert cv["status"] == "incomplete" and cv["not_verified_criteria"] == ["certificates"]
    item = next(b for b in cv["breakdown"] if b["criterion_id"] == "certificates")
    assert item["score"] is None and item["weighted_contribution"] is None


def test_deterministic():
    r = {"cv": dict(zip(CV_IDS, [63, 71, 88, 55, 40, 90])), "interview": dict(zip(IV_IDS, [77, 64, 81, 59]))}
    assert len({score_model(MODEL, r)["total_indicative_score"] for _ in range(20)}) == 1


def test_weight_overrides_must_be_valid():
    even_cv = {c: 1 / 6 for c in CV_IDS}
    res = score_model(MODEL, ratings(cv=60, interview=90), weights={"cv": even_cv},
                      component_weights={"cv": 0.5, "interview": 0.5})
    assert res["total_indicative_score"] == 75
    with pytest.raises(ScoringError):
        score_model(MODEL, ratings(), component_weights={"cv": 0.5, "interview": 0.6})
    with pytest.raises(ScoringError):
        score_model(MODEL, ratings(), component_weights={"cv": 1.0})
    with pytest.raises(ScoringError):
        score_model(MODEL, ratings(), weights={"cv": {c: 0.5 for c in CV_IDS}})
    with pytest.raises(ScoringError):
        score_model(MODEL, ratings(), weights={"coding_exercise": {}})


@pytest.mark.parametrize("mutate", [
    lambda r: r["cv"].update(projects=101),
    lambda r: r["interview"].update(technical_accuracy=-1),
    lambda r: r["cv"].update(gpa=90),
    lambda r: r["cv"].update(university_prestige=90),
    lambda r: r["interview"].update(accent=10),
    lambda r: r["cv"].update(made_up=10),
    lambda r: r.update(coding_exercise={"x": 1}),
])
def test_rejects_invalid_or_excluded(mutate):
    r = ratings()
    mutate(r)
    with pytest.raises(ScoringError):
        score_model(MODEL, r)


def test_cv_criteria_cannot_be_rated_under_interview():
    r = ratings()
    r["interview"]["projects"] = 100
    with pytest.raises(ScoringError):
        score_model(MODEL, r)


def test_optional_component_renormalises_when_absent():
    model = copy.deepcopy(MODEL)
    model["components"].append({"id": "coding_exercise", "name": "Coding exercise", "weight": 0.2,
                                "required_for_final": False, "rubric_id": "x", "rubric_version": "1.0.0",
                                "criteria": [{**MODEL["components"][1]["criteria"][0], "id": "solution_quality",
                                              "weight": 1.0}]})
    cw = {"cv": 0.32, "interview": 0.48, "coding_exercise": 0.2}
    res = score_model(model, ratings(cv=50, interview=100), component_weights=cw)
    assert res["final_status"] == "complete"
    assert res["total_indicative_score"] == round((0.32 * 50 + 0.48 * 100) / 0.8, 2)

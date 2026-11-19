import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.modules.cv_parser import parse_cv
from app.modules.interview_analyzer import analyze_interview
from app.modules.scoring_engine import ScoringError, load_rubric, score_candidate

rubric = load_rubric(config.RUBRIC_PATH)
ALL = {c["id"]: 100 for c in rubric["criteria"]}


def test_weights_sum_to_one():
    assert abs(sum(c["weight"] for c in rubric["criteria"]) - 1) < 1e-9


def test_score_weighted_sum():
    assert score_candidate(rubric, ALL)["score"] == 100
    r = {**ALL, "coding_exercise_performance": 0}
    assert score_candidate(rubric, r)["score"] == 70


def test_rejects_bad_inputs():
    with pytest.raises(ScoringError):
        score_candidate(rubric, {**ALL, "coding_exercise_performance": 101})
    with pytest.raises(ScoringError):
        score_candidate(rubric, {**ALL, "accent": 50})
    with pytest.raises(ScoringError):
        score_candidate(rubric, ALL, {k: 0.5 for k in ALL})


def test_not_verified_not_zero():
    res = score_candidate(rubric, {**ALL, "relevant_projects_and_practical_work": None})
    assert not res["complete"] and "relevant_projects_and_practical_work" in res["not_verified_criteria"]


def test_cv_parser_not_verified_and_snippets():
    cv = (config.SAMPLE_DATA / "cvs" / "cv_03_sam_rivera.txt").read_text()
    out = parse_cv(cv)
    assert out["education"]["status"] == "not_verified"
    assert out["projects"]["status"] == "not_verified"
    for it in out["skills"]["items"]:
        assert cv[it["char_start"]:it["char_end"]] == it["source_snippet"]


def test_interview_comments_have_evidence():
    t = (config.SAMPLE_DATA / "interviews" / "interview_01.txt").read_text()
    res = analyze_interview(t, rubric)
    assert res["comments"] and all(c["timestamp"] and c["evidence_quote"] for c in res["comments"])
    assert any(c["uncertainty"]["flag"] for c in res["comments"])


def test_api():
    with TestClient(app) as c:
        assert c.get("/health").json() == {"status": "ok"}
        assert len(c.get("/rubric").json()["criteria"]) == 5
        assert len(c.get("/candidates").json()) >= 3
        r = c.post("/score", json={"ratings": ALL})
        assert r.json()["score"] == 100
        assert c.post("/score", json={"ratings": {"hobbies": 5}}).status_code == 422

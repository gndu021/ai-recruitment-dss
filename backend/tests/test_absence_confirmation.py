"""Absence confirmation rule: a reviewer may confirm that a CV section is absent (rubric absence_policy).

The rule was approved by the project team on 2026-12-02 (formal IE sign-off pending). Missing data is still never zero by itself: only an explicit
reviewer confirmation on a criterion the IE team marked moves it to the rubric's absent_score.
"""
import copy

import pytest
from pydantic import ValidationError

from app import config
from app.database import SessionLocal
from app.models import AuditLog
from app.modules.scoring_engine import CONFIRMED_ABSENT, ScoringError, flatten_criteria, load_scoring_model, score_model
from app.schemas.rubric import ComponentRubric
from conftest import API

MODEL = load_scoring_model(config.SCORING_MODEL_PATH)
CV = {"technical_skills": 80, "projects": 90, "experience": None, "education": 70, "certificates": 50,
      "evidence_clarity": 100}
INTERVIEW = {"technical_accuracy": 90, "problem_solving": 80, "software_fundamentals": 70, "explanation_clarity": 100}
REASON = "Checked the whole CV: there is no experience section at all."


def _criterion(evaluation, component, criterion):
    comp = next(c for c in evaluation["components"] if c["component_id"] == component)
    return next(c for c in comp["criterion_scores"] if c["criterion_id"] == criterion)


def _audit(entity_id, action):
    with SessionLocal() as db:
        return db.query(AuditLog).filter_by(entity_id=str(entity_id), action=action).all()


# --- rubric files and schema -------------------------------------------------------------
def test_rubric_marks_only_experience_and_certificates():
    policies = {c["id"]: c["absence_policy"] for c in flatten_criteria(MODEL) if c.get("absence_policy")}
    assert set(policies) == {"experience", "certificates"}
    for p in policies.values():
        assert p["absent_score"] == 0 and p["status"] == "team_approved"


def _cv_rubric():
    import json
    return json.loads((config.SCORING_MODEL_PATH.parent / "cv_rubric.json").read_text(encoding="utf-8"))


def test_absent_score_must_be_in_lowest_band():
    rubric = _cv_rubric()
    exp = next(c for c in rubric["criteria"] if c["id"] == "experience")
    exp["absence_policy"]["absent_score"] = 35
    with pytest.raises(ValidationError):
        ComponentRubric.model_validate(rubric)


def test_absence_policy_is_cv_only():
    rubric = _cv_rubric()
    rubric["criteria"][0]["evidence_sources"] = ["interview"]
    rubric["criteria"][0]["absence_policy"] = {"absent_score": 0, "status": "pending_ie_approval"}
    rubric["component"] = "interview"
    with pytest.raises(ValidationError, match="absence_policy|may only use"):
        ComponentRubric.model_validate(rubric)


# --- engine --------------------------------------------------------------------------------
def test_engine_uses_rubric_absent_score():
    r = score_model(MODEL, {"cv": {**CV, "experience": CONFIRMED_ABSENT}, "interview": INTERVIEW})
    cv = next(c for c in r["components"] if c["component_id"] == "cv")
    item = next(b for b in cv["breakdown"] if b["criterion_id"] == "experience")
    assert item["status"] == "confirmed_absent" and item["score"] == 0 and item["weighted_contribution"] == 0
    assert item["absence_rule_status"] == "team_approved"
    assert cv["status"] == "complete" and r["complete"] is True
    # Same as an explicit 0, so the interview score and the formula are unaffected.
    explicit = score_model(MODEL, {"cv": {**CV, "experience": 0}, "interview": INTERVIEW})
    assert r["total_indicative_score"] == explicit["total_indicative_score"]


def test_engine_follows_a_changed_absent_score():
    model = copy.deepcopy(MODEL)
    cv = next(c for c in model["components"] if c["id"] == "cv")
    next(c for c in cv["criteria"] if c["id"] == "experience")["absence_policy"]["absent_score"] = 10
    r = score_model(model, {"cv": {**CV, "experience": CONFIRMED_ABSENT}})
    assert next(b for b in r["components"][0]["breakdown"] if b["criterion_id"] == "experience")["score"] == 10


def test_not_verified_still_blocks_the_final_score():
    r = score_model(MODEL, {"cv": CV, "interview": INTERVIEW})
    assert r["complete"] is False and r["total_indicative_score"] is None


@pytest.mark.parametrize("component,criterion", [("cv", "projects"), ("interview", "technical_accuracy")])
def test_absence_rejected_where_rubric_does_not_allow_it(component, criterion):
    ratings = {"cv": {**CV, "experience": 0}, "interview": dict(INTERVIEW)}
    ratings[component][criterion] = CONFIRMED_ABSENT
    with pytest.raises(ScoringError, match="does not allow a confirmed absence"):
        score_model(MODEL, ratings)


# --- API -----------------------------------------------------------------------------------
def test_score_with_confirmed_absence(client):
    cid = client.post(f"{API}/candidates", json={"consent_verified": True}).json()["id"]
    ratings = {"cv": {**CV, "experience": "confirmed_absent", "certificates": "confirmed_absent"}, "interview": INTERVIEW}
    r = client.post(f"{API}/candidates/{cid}/score", json={"ratings": ratings})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["complete"] is True and body["total_indicative_score"] is not None
    exp = _criterion(body, "cv", "experience")
    assert exp["status"] == "confirmed_absent" and exp["human_final_score"] == 0
    assert exp["absence_rule_status"] == "team_approved"
    assert _criterion(body, "cv", "projects")["absence_rule_status"] is None

    ev_id = _evaluation_id(cid)
    rows = _audit(ev_id, "absence_confirmed")
    assert sorted(a.after["criterion"] for a in rows) == ["cv.certificates", "cv.experience"]
    assert all(a.actor == "reviewer" and a.after["rule_status"] == "team_approved" for a in rows)
    scored = _audit(ev_id, "score_computed")[-1]
    assert scored.after["confirmed_absent"] == ["cv.experience", "cv.certificates"]

    # Re-scoring with the same confirmation does not log it again.
    assert client.post(f"{API}/candidates/{cid}/score", json={"ratings": ratings}).status_code == 200
    assert len(_audit(ev_id, "absence_confirmed")) == 2


def _evaluation_id(cid):
    import uuid

    from app.models import EvaluationScore
    with SessionLocal() as db:
        return db.query(EvaluationScore).filter_by(candidate_id=uuid.UUID(cid)).one().id


def test_score_rejects_absence_on_other_criteria(client):
    cid = client.post(f"{API}/candidates", json={"consent_verified": True}).json()["id"]
    r = client.post(f"{API}/candidates/{cid}/score",
                    json={"ratings": {"cv": {**CV, "projects": "confirmed_absent"}}})
    assert r.status_code == 422 and "does not allow a confirmed absence" in r.text
    r = client.post(f"{API}/candidates/{cid}/score", json={"ratings": {"cv": {**CV, "experience": "absent"}}})
    assert r.status_code == 422


def test_override_confirms_and_reverts_absence(client):
    cid = client.post(f"{API}/candidates", json={"consent_verified": True}).json()["id"]
    body = client.post(f"{API}/candidates/{cid}/score", json={"ratings": {"cv": CV, "interview": INTERVIEW}}).json()
    assert body["complete"] is False

    r = client.patch(f"{API}/candidates/{cid}/override", json={
        "component_id": "cv", "criterion_id": "experience", "human_final_score": "confirmed_absent", "reason": REASON})
    assert r.status_code == 200, r.text
    body = r.json()
    exp = _criterion(body, "cv", "experience")
    assert body["complete"] is True and exp["status"] == "confirmed_absent" and exp["human_final_score"] == 0
    assert exp["override"]["previous_score"] is None and exp["override"]["reason"] == REASON
    rows = _audit(_evaluation_id(cid), "absence_confirmed")
    assert len(rows) == 1 and rows[0].reason == REASON and rows[0].before["score"] is None

    # Same value again: nothing to change.
    again = client.patch(f"{API}/candidates/{cid}/override", json={
        "component_id": "cv", "criterion_id": "experience", "human_final_score": "confirmed_absent", "reason": REASON})
    assert again.status_code == 422

    # Later evidence: the reviewer replaces the confirmation with a real rating.
    r = client.patch(f"{API}/candidates/{cid}/override", json={
        "component_id": "cv", "criterion_id": "experience", "human_final_score": 40,
        "reason": "Candidate mentioned a summer internship in the interview."})
    exp = _criterion(r.json(), "cv", "experience")
    assert exp["status"] == "scored" and exp["human_final_score"] == 40
    assert exp["override"]["previous_score"] == "confirmed_absent"


def test_override_keeps_absence_of_other_criteria(client):
    cid = client.post(f"{API}/candidates", json={"consent_verified": True}).json()["id"]
    client.post(f"{API}/candidates/{cid}/score",
                json={"ratings": {"cv": {**CV, "experience": "confirmed_absent"}, "interview": INTERVIEW}})
    r = client.patch(f"{API}/candidates/{cid}/override", json={
        "component_id": "cv", "criterion_id": "projects", "human_final_score": 60, "reason": "Projects are smaller than listed."})
    assert _criterion(r.json(), "cv", "experience")["status"] == "confirmed_absent"


def test_override_rejects_absence_on_other_criteria(client):
    cid = client.post(f"{API}/candidates", json={"consent_verified": True}).json()["id"]
    client.post(f"{API}/candidates/{cid}/score", json={"ratings": {"cv": CV}})
    r = client.patch(f"{API}/candidates/{cid}/override", json={
        "component_id": "cv", "criterion_id": "education", "human_final_score": "confirmed_absent", "reason": REASON})
    assert r.status_code == 422


def test_ie_admin_cannot_confirm_absence(app_client, admin_headers):
    r = app_client.post(f"{API}/scoring/simulate", headers=admin_headers,
                        json={"ratings": {"cv": {**CV, "experience": "confirmed_absent"}}})
    assert r.status_code == 200          # what-if preview only, nothing stored
    cid = app_client.post(f"{API}/candidates", json={"consent_verified": True}, headers=admin_headers)
    assert cid.status_code == 403        # candidate writes and scoring are hr_reviewer only

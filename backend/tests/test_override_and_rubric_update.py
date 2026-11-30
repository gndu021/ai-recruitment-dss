"""PATCH /candidates/{id}/override and PUT /rubrics/active."""
import pytest

from app.database import SessionLocal
from app.models import AuditLog, RubricConfig
from app.seed import sync_rubric_from_file
from conftest import API

CV = {"technical_skills": 80, "projects": 90, "experience": 60, "education": 70, "certificates": 50,
      "evidence_clarity": 100}
INTERVIEW = {"technical_accuracy": 90, "problem_solving": 80, "software_fundamentals": 70, "explanation_clarity": 100}


def _scored_candidate(client, ratings):
    cid = client.post(f"{API}/candidates", json={"consent_verified": True}).json()["id"]
    assert client.post(f"{API}/candidates/{cid}/score", json={"ratings": ratings}).status_code == 200
    return cid


def _criterion(evaluation, component, criterion):
    comp = next(c for c in evaluation["components"] if c["component_id"] == component)
    return next(c for c in comp["criterion_scores"] if c["criterion_id"] == criterion)


def test_override_recomputes_and_records_who_why_and_previous_value(client):
    cid = _scored_candidate(client, {"cv": CV, "interview": INTERVIEW})
    before = client.get(f"{API}/candidates/{cid}/evaluation").json()["total_indicative_score"]
    r = client.patch(f"{API}/candidates/{cid}/override", json={
        "component_id": "cv", "criterion_id": "projects", "human_final_score": 40,
        "reason": "Projects are tutorial clones; confirmed in interview at 03:10."})
    assert r.status_code == 200, r.text
    body = r.json()
    # projects weigh 0.30 inside CV (0.40 of final): -50 points -> -6.0 on the final score
    assert body["total_indicative_score"] == round(before - 0.4 * 0.30 * 50, 2)
    item = _criterion(body, "cv", "projects")
    assert item["human_final_score"] == 40
    assert item["override"]["previous_score"] == 90 and item["override"]["by"] == "reviewer"
    assert item["override"]["reason"].startswith("Projects are tutorial clones")
    assert _criterion(body, "cv", "technical_skills")["override"] is None
    assert body["reviewer_override_reason"].startswith("Projects are tutorial clones")
    assert client.get(f"{API}/candidates/{cid}").json()["status"] == "reviewed"

    with SessionLocal() as db:
        entry = db.query(AuditLog).filter_by(action="score_overridden").order_by(AuditLog.created_at.desc()).first()
        assert entry.actor == "reviewer" and entry.reason.startswith("Projects are tutorial clones")
        assert entry.before["score"] == 90 and entry.after["score"] == 40
        assert entry.before["total_indicative_score"] == before


def test_override_history_is_kept_per_criterion(client, anon):
    from conftest import login
    cid = _scored_candidate(client, {"cv": CV, "interview": INTERVIEW})
    client.patch(f"{API}/candidates/{cid}/override", json={
        "component_id": "interview", "criterion_id": "problem_solving", "human_final_score": 60, "reason": "first reviewer check"})
    second = anon.patch(f"{API}/candidates/{cid}/override", headers=login(anon, "reviewer2"), json={
        "component_id": "cv", "criterion_id": "education", "human_final_score": 80, "reason": "second reviewer"})
    body = second.json()
    assert _criterion(body, "interview", "problem_solving")["override"]["by"] == "reviewer"   # kept
    assert _criterion(body, "cv", "education")["override"]["by"] == "reviewer2"


def test_override_to_not_verified_blocks_final_score(client):
    cid = _scored_candidate(client, {"cv": CV, "interview": INTERVIEW})
    body = client.patch(f"{API}/candidates/{cid}/override", json={
        "component_id": "cv", "criterion_id": "certificates", "human_final_score": None,
        "reason": "Certificate could not be verified."}).json()
    assert body["total_indicative_score"] is None and body["final_status"] == "incomplete"


def test_override_on_cv_only_candidate_keeps_interview_missing(client):
    cid = _scored_candidate(client, {"cv": CV})
    body = client.patch(f"{API}/candidates/{cid}/override", json={
        "component_id": "cv", "criterion_id": "projects", "human_final_score": 70, "reason": "re-checked against the CV"}).json()
    assert body["final_status"] == "missing_component" and body["missing_components"] == ["interview"]
    assert _criterion(body, "cv", "projects")["human_final_score"] == 70


@pytest.mark.parametrize("payload,status", [
    ({"component_id": "cv", "criterion_id": "gpa", "human_final_score": 50, "reason": "excluded criterion"}, 422),
    ({"component_id": "interview", "criterion_id": "projects", "human_final_score": 50, "reason": "wrong component"}, 422),
    ({"component_id": "cv", "criterion_id": "projects", "human_final_score": 150, "reason": "out of range"}, 422),
    ({"component_id": "cv", "criterion_id": "projects", "human_final_score": 50, "reason": "too short"}, 422),   # reason under 15 characters
    ({"component_id": "cv", "criterion_id": "projects", "human_final_score": 90, "reason": "same value as before"}, 422),
])
def test_override_validation(client, payload, status):
    cid = _scored_candidate(client, {"cv": CV, "interview": INTERVIEW})
    assert client.patch(f"{API}/candidates/{cid}/override", json=payload).status_code == status


def test_override_requires_existing_evaluation(client):
    cid = client.post(f"{API}/candidates", json={"consent_verified": True}).json()["id"]
    r = client.patch(f"{API}/candidates/{cid}/override", json={
        "component_id": "cv", "criterion_id": "projects", "human_final_score": 50, "reason": "no score exists yet"})
    assert r.status_code == 409


# --- PUT /rubrics/active ---------------------------------------------------------------

def _weights(rubric):
    return ({c["id"]: c["weight"] for c in rubric["components"]},
            {c["id"]: {k["id"]: k["weight"] for k in c["criteria"]} for c in rubric["components"]})


@pytest.mark.parametrize("body", [
    {"reason": "nothing to change"},
    {"component_weights": {"cv": 0.5, "interview": 0.6}, "reason": "sum is 1.1"},
    {"component_weights": {"cv": 1.0, "interview": 0.0}, "reason": "required component at zero"},
    {"component_weights": {"cv": 1.0}, "reason": "missing component"},
    {"weights": {"cv": {"projects": 1.0}}, "reason": "missing criteria"},
    {"weights": {"cv": {"technical_skills": 0.25, "projects": 0.30, "experience": 0.15, "education": 0.15,
                        "certificates": 0.10, "gpa": 0.05}}, "reason": "excluded criterion"},
    {"weights": {"coding_exercise": {"x": 1.0}}, "reason": "unknown component"},
    {"component_weights": {"cv": 0.4, "interview": 0.6}, "reason": "weights are unchanged"},
    {"component_weights": {"cv": 0.5, "interview": 0.5}, "reason": "too short"},
])
def test_rubric_update_validation(anon, admin_headers, body):
    assert anon.put(f"{API}/rubrics/active", json=body, headers=admin_headers).status_code == 422


def test_rubric_update_creates_new_version_and_survives_restart(anon, client, admin_headers):
    original = anon.get(f"{API}/rubrics/active").json()
    orig_cw, orig_w = _weights(original)
    cv_weights = {**orig_w["cv"], "projects": 0.35, "evidence_clarity": 0.0}
    r = anon.put(f"{API}/rubrics/active", headers=admin_headers, json={
        "component_weights": {"cv": 0.35, "interview": 0.65}, "weights": {"cv": cv_weights},
        "reason": "IE sensitivity review: interview evidence is more reliable."})
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["version"] == original["version"].split("+")[0] + "+w1"
    assert new["approved_by"] == "ieadmin" and new["is_active"]
    assert _weights(new) == ({"cv": 0.35, "interview": 0.65}, {**orig_w, "cv": cv_weights})
    assert new["excluded_criteria"] == original["excluded_criteria"]          # safeguards untouched

    # New scores use the new weights; the version is recorded on the evaluation.
    cid = _scored_candidate(client, {"cv": {k: 100 for k in CV}, "interview": {k: 0 for k in INTERVIEW}})
    ev = client.get(f"{API}/candidates/{cid}/evaluation").json()
    assert ev["total_indicative_score"] == 35.0 and ev["model_version"] == new["version"]

    # Startup sync must not re-activate the file version over the IE's change.
    with SessionLocal() as db:
        assert sync_rubric_from_file(db).version == new["version"]
    assert anon.get(f"{API}/rubrics/active").json()["version"] == new["version"]

    history = anon.get(f"{API}/rubrics").json()
    assert [h["version"] for h in history[:2]] == [new["version"], original["version"]]
    assert sum(h["is_active"] for h in history) == 1
    with SessionLocal() as db:
        entry = db.query(AuditLog).filter_by(action="rubric_weights_updated").order_by(
            AuditLog.created_at.desc()).first()
        assert entry.actor == "ieadmin" and entry.reason.startswith("IE sensitivity review")
        assert entry.before["component_weights"] == orig_cw and entry.after["version"] == new["version"]

    # Restore the IE file weights for the rest of the test session (creates +w2).
    restored = anon.put(f"{API}/rubrics/active", headers=admin_headers, json={
        "component_weights": orig_cw, "weights": orig_w, "reason": "restore baseline weights"}).json()
    assert restored["version"].endswith("+w2") and _weights(restored) == (orig_cw, orig_w)
    with SessionLocal() as db:
        assert db.query(RubricConfig).filter_by(is_active=True).count() == 1


def test_adding_interview_keeps_cv_overrides_and_history_lists_them(client):
    cid = _scored_candidate(client, {"cv": CV})
    client.patch(f"{API}/candidates/{cid}/override", json={
        "component_id": "cv", "criterion_id": "projects", "human_final_score": 55,
        "reason": "Project outcome not confirmed in the CV."})
    cv_now = {**CV, "projects": 55}
    body = client.post(f"{API}/candidates/{cid}/score", json={"ratings": {"cv": cv_now, "interview": INTERVIEW}}).json()
    assert body["final_status"] == "complete"
    assert _criterion(body, "cv", "projects")["override"]["previous_score"] == 90
    assert client.get(f"{API}/candidates/{cid}").json()["status"] == "reviewed"
    history = client.get(f"{API}/candidates/{cid}/history").json()
    assert [h["action"] for h in history] == ["score_computed", "score_overridden", "score_computed",
                                               "candidate_created"]
    assert history[1]["reason"] == "Project outcome not confirmed in the CV." and history[1]["actor"] == "reviewer"
    detail = client.get(f"{API}/candidates/{cid}").json()
    assert detail["has_interview_media"] is False


def test_sensitivity_preview_is_read_only_and_ie_only(anon, client, admin_headers):
    full = _scored_candidate(client, {"cv": {k: 100 for k in CV}, "interview": {k: 0 for k in INTERVIEW}})
    cv_only = _scored_candidate(client, {"cv": CV})
    body = {"component_weights": {"cv": 0.7, "interview": 0.3}}
    assert client.post(f"{API}/scoring/sensitivity", json=body).status_code == 403        # HR reviewer
    r = anon.post(f"{API}/scoring/sensitivity", json=body, headers=admin_headers)
    assert r.status_code == 200, r.text
    rows = {row["candidate_id"]: row for row in r.json()["rows"]}
    assert rows[full]["current_score"] == 40.0 and rows[full]["new_score"] == 70.0
    assert rows[cv_only]["new_score"] is None and rows[cv_only]["new_rank"] is None
    assert rows[cv_only]["final_status"] == "missing_component"
    assert client.get(f"{API}/candidates/{full}/evaluation").json()["total_indicative_score"] == 40.0  # unchanged
    bad = anon.post(f"{API}/scoring/sensitivity", json={"component_weights": {"cv": 0.7, "interview": 0.7}},
                    headers=admin_headers)
    assert bad.status_code == 422


def test_audit_log_filters_codes_and_actors(anon, client, admin_headers):
    cid = client.post(f"{API}/candidates", json={"consent_verified": True}).json()["id"]
    code = client.get(f"{API}/candidates/{cid}").json()["anonymized_code"]
    client.post(f"{API}/candidates/{cid}/score", json={"ratings": {"cv": CV}})
    rows = anon.get(f"{API}/audit-logs", params={"action": "score_computed", "limit": 5}, headers=admin_headers).json()
    assert rows[0]["candidate_code"] == code
    from datetime import date, timedelta
    today = date.today()
    assert anon.get(f"{API}/audit-logs", params={"date_from": str(today + timedelta(days=2))},
                    headers=admin_headers).json() == []
    assert anon.get(f"{API}/audit-logs", params={"date_from": str(today - timedelta(days=1)),
                                                  "date_to": str(today + timedelta(days=1))}, headers=admin_headers).json()
    actors = anon.get(f"{API}/audit-logs/actors", headers=admin_headers).json()
    assert {"actor": "reviewer", "actor_role": "hr_reviewer"} in actors
    history = anon.get(f"{API}/rubrics", headers=admin_headers).json()
    assert any(h["change_reason"] for h in history if "+w" in h["version"])

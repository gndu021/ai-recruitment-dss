import pytest
from fastapi.testclient import TestClient

from app.main import app

API = "/api/v1"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health(client):
    assert client.get(f"{API}/health").json() == {"status": "ok", "database": "ok"}


def test_unversioned_routes_removed(client):
    assert client.get("/health").status_code == 404


def test_active_rubric(client):
    r = client.get(f"{API}/rubrics/active").json()
    assert r["is_active"] and r["version"] == "1.2.0"
    assert len(r["criteria"]) == 5 and r["job_role_title"] == "Junior Software Developer"


def test_seeded_candidates_and_detail(client):
    lst = client.get(f"{API}/candidates").json()
    assert [c["anonymized_code"] for c in lst][:3] == ["CAND-001", "CAND-002", "CAND-003"]
    d = client.get(f"{API}/candidates/{lst[0]['id']}").json()
    assert d["extracted_profile"]["section_status"]["skills"] == "verified"
    assert d["interview_analysis"]["rubric_observations"]
    assert "name" not in d


def test_consent_required(client):
    assert client.post(f"{API}/candidates", json={"consent_verified": False}).status_code == 422
    r = client.post(f"{API}/candidates", json={"consent_verified": True, "cv_text": "SKILLS\nPython"})
    assert r.status_code == 201 and r.json()["status"] == "uploaded"


def test_score_persists_and_is_audited(client):
    cid = client.get(f"{API}/candidates").json()[0]["id"]
    ratings = {"coding_exercise": 80, "technical_interview": 70, "relevant_projects": 75,
               "cs_foundations": None, "tech_communication": 60}
    r = client.post(f"{API}/candidates/{cid}/score", json={"ratings": ratings})
    assert r.status_code == 200
    body = r.json()
    assert body["total_indicative_score"] == 24 + 21 + 15 + 6
    assert body["complete"] is False and body["not_verified_criteria"] == ["cs_foundations"]
    assert body["decision_support_only"] is True and body["advisory_notice"]
    ev = client.get(f"{API}/candidates/{cid}/evaluation").json()
    assert ev["total_indicative_score"] == body["total_indicative_score"]
    assert client.get(f"{API}/candidates/{cid}").json()["status"] == "scored"

    from app.database import SessionLocal
    from app.models import AuditLog
    with SessionLocal() as db:
        assert db.query(AuditLog).filter_by(action="score_computed").count() >= 1


def test_score_rejects_excluded_and_out_of_range(client):
    cid = client.get(f"{API}/candidates").json()[0]["id"]
    assert client.post(f"{API}/candidates/{cid}/score", json={"ratings": {"hobbies": 50}}).status_code == 422
    assert client.post(f"{API}/candidates/{cid}/score",
                       json={"ratings": {"coding_exercise": 150}}).status_code == 422


def test_simulate_is_stateless(client):
    r = client.post(f"{API}/scoring/simulate", json={
        "ratings": {"coding_exercise": 100, "technical_interview": 0, "relevant_projects": 0,
                    "cs_foundations": 0, "tech_communication": 0},
        "weights": {"coding_exercise": 0.6, "technical_interview": 0.1, "relevant_projects": 0.1,
                    "cs_foundations": 0.1, "tech_communication": 0.1}})
    assert r.status_code == 200 and r.json()["total_indicative_score"] == 60
    assert r.json()["candidate_id"] is None


def test_unknown_candidate_404(client):
    assert client.get(f"{API}/candidates/00000000-0000-0000-0000-000000000000").status_code == 404


@pytest.mark.parametrize("method,path", [
    ("post", "/parse-cv"), ("post", "/analyze-interview"), ("patch", "/override")])
def test_feature_branch_stubs_return_501(client, method, path):
    cid = client.get(f"{API}/candidates").json()[0]["id"]
    body = {"criterion_id": "coding_exercise", "human_final_score": 50, "reason": "test reason"}
    r = getattr(client, method)(f"{API}/candidates/{cid}{path}", json=body)
    assert r.status_code == 501


def test_put_rubric_stub_501(client):
    r = client.put(f"{API}/rubrics/active", json={"weights": {}, "reason": "testing"})
    assert r.status_code == 501

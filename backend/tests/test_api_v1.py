import pytest


API = "/api/v1"


def test_health(client):
    assert client.get(f"{API}/health").json() == {"status": "ok", "database": "ok"}


def test_unversioned_routes_removed(client):
    assert client.get("/health").status_code == 404


CV = {"technical_skills": 80, "projects": 90, "experience": 60, "education": 70, "certificates": 50,
      "evidence_clarity": 100}
INTERVIEW = {"technical_accuracy": 90, "problem_solving": 80, "software_fundamentals": 70, "explanation_clarity": 100}
CV_SCORE = 0.25 * 80 + 0.30 * 90 + 0.15 * 60 + 0.15 * 70 + 0.10 * 50 + 0.05 * 100     # 76.5
INTERVIEW_SCORE = 0.40 * 90 + 0.30 * 80 + 0.20 * 70 + 0.10 * 100                        # 84.0


def test_active_rubric(client):
    r = client.get(f"{API}/rubrics/active").json()
    assert r["is_active"] and r["version"] == "2.1.0" and r["model_key"] == "junior_developer_two_stage"
    assert [(c["id"], c["weight"], len(c["criteria"])) for c in r["components"]] == [("cv", 0.4, 6),
                                                                                    ("interview", 0.6, 4)]
    assert r["job_role_title"] == "Junior Software Developer"
    assert {"age", "city", "gpa"} <= {e["id"] for e in r["excluded_criteria"]}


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

    cv_only = client.post(f"{API}/candidates/{cid}/score", json={"ratings": {"cv": CV}}).json()
    assert cv_only["total_indicative_score"] is None and cv_only["final_status"] == "missing_component"
    assert cv_only["missing_components"] == ["interview"]
    assert next(c for c in cv_only["components"] if c["component_id"] == "cv")["score"] == round(CV_SCORE, 2)

    r = client.post(f"{API}/candidates/{cid}/score", json={"ratings": {"cv": CV, "interview": INTERVIEW}})
    assert r.status_code == 200
    body = r.json()
    assert body["total_indicative_score"] == round(0.4 * CV_SCORE + 0.6 * INTERVIEW_SCORE, 2)
    assert body["final_status"] == "complete" and body["complete"] is True
    assert body["decision_support_only"] is True and body["advisory_notice"]
    ev = client.get(f"{API}/candidates/{cid}/evaluation").json()
    assert ev["total_indicative_score"] == body["total_indicative_score"]
    assert [c["component_id"] for c in ev["components"]] == ["cv", "interview"]
    assert len(ev["components"][0]["criterion_scores"]) == 6
    assert client.get(f"{API}/candidates/{cid}").json()["status"] == "scored"

    from app.database import SessionLocal
    from app.models import AuditLog
    with SessionLocal() as db:
        assert db.query(AuditLog).filter_by(action="score_computed").count() >= 2


def test_unverified_criterion_blocks_final(client):
    cid = client.get(f"{API}/candidates").json()[0]["id"]
    body = client.post(f"{API}/candidates/{cid}/score",
                       json={"ratings": {"cv": {**CV, "certificates": None}, "interview": INTERVIEW}}).json()
    assert body["total_indicative_score"] is None and body["final_status"] == "incomplete"
    cv = next(c for c in body["components"] if c["component_id"] == "cv")
    assert cv["not_verified_criteria"] == ["certificates"]


@pytest.mark.parametrize("ratings", [
    {"cv": {"hobbies": 50}},
    {"cv": {"gpa": 90}},
    {"interview": {"accent": 10}},
    {"cv": {"projects": 150}},
    {"interview": {"projects": 80}},
    {"coding_exercise": {"x": 1}},
])
def test_score_rejects_excluded_unknown_and_out_of_range(client, ratings):
    cid = client.get(f"{API}/candidates").json()[0]["id"]
    assert client.post(f"{API}/candidates/{cid}/score", json={"ratings": ratings}).status_code == 422


def test_simulate_is_stateless(client):
    r = client.post(f"{API}/scoring/simulate", json={
        "ratings": {"cv": {k: 100 for k in CV}, "interview": {k: 0 for k in INTERVIEW}},
        "component_weights": {"cv": 0.7, "interview": 0.3}})
    assert r.status_code == 200 and r.json()["total_indicative_score"] == 70
    assert r.json()["candidate_id"] is None


def test_unknown_candidate_404(client):
    assert client.get(f"{API}/candidates/00000000-0000-0000-0000-000000000000").status_code == 404


def test_candidate_list_has_score_summary(client):
    rows = client.get(f"{API}/candidates").json()
    assert {"cv_score", "interview_score", "total_indicative_score", "final_status", "warning_count",
            "interview_checks", "has_cv", "has_interview"} <= set(rows[0])
    cid = client.post(f"{API}/candidates", json={"consent_verified": True}).json()["id"]
    client.post(f"{API}/candidates/{cid}/score", json={"ratings": {"cv": CV}})
    row = next(r for r in client.get(f"{API}/candidates").json() if r["id"] == cid)
    assert row["cv_score"] == round(CV_SCORE, 2) and row["interview_score"] is None
    assert row["total_indicative_score"] is None and row["final_status"] == "missing_component"
    assert not row["has_cv"] and row["warning_count"] == 0
    assert "cv_text" not in row and "name" not in row

"""KVKK erasure: DELETE /candidates/{id} removes personal data and keeps an audit-linked tombstone."""
import uuid

import pytest

from app import config
from app.database import SessionLocal
from app.models import AuditLog, EvaluationScore, ExtractedProfile, InterviewAnalysis
from conftest import API, login

CV_TEXT = ("SKILLS\nPython, SQL\n\nPROJECTS\nStock tracker - Python, SQL. I built the REST API and wrote tests.\n\n"
           "EDUCATION\nBSc Computer Engineering\n")
TRANSCRIPT = "[00:00:01] Interviewer: Indeks ne işe yarar?\n[00:00:05] Candidate: Aramayı hızlandırır, B-tree kullanır.\n"
CV = {"technical_skills": 60, "projects": 70, "experience": "confirmed_absent", "education": 70,
      "certificates": "confirmed_absent", "evidence_clarity": 60}
INTERVIEW = {"technical_accuracy": 70, "problem_solving": 60, "software_fundamentals": 60, "explanation_clarity": 70}
REASON = "Candidate asked for deletion of personal data (KVKK)."


@pytest.fixture
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STORAGE_PATH", tmp_path)
    return tmp_path


def _full_candidate(client):
    c = client.post(f"{API}/candidates", json={"consent_verified": True}).json()
    cid = c["id"]
    assert client.post(f"{API}/candidates/{cid}/parse-cv",
                       files={"file": ("cv.txt", CV_TEXT.encode(), "text/plain")}).status_code == 200
    assert client.post(f"{API}/candidates/{cid}/analyze-interview", data={"transcript_text": TRANSCRIPT}).status_code == 200
    assert client.post(f"{API}/candidates/{cid}/score", json={"ratings": {"cv": CV, "interview": INTERVIEW}}).status_code == 200
    return c


def _erase(client, cid, code, reason=REASON):
    return client.request("DELETE", f"{API}/candidates/{cid}", json={"anonymized_code": code, "reason": reason})


def test_erasure_removes_data_files_and_keeps_tombstone(client, storage):
    c = _full_candidate(client)
    cid, code = c["id"], c["anonymized_code"]
    assert any((storage / "candidates" / cid).rglob("*"))
    with SessionLocal() as db:
        ev_ids = [str(e.id) for e in db.query(EvaluationScore).filter_by(candidate_id=uuid.UUID(cid))]
    history_before = {r["action"] for r in client.get(f"{API}/candidates/{cid}/history").json()}

    r = _erase(client, cid, code)
    assert r.status_code == 200, r.text
    receipt = r.json()
    assert receipt["anonymized_code"] == code and receipt["removed"]["files"] >= 1
    assert receipt["removed"]["extracted_profiles"] == 1 and receipt["removed"]["evaluations"] == 1
    assert receipt["removed"]["cv_text_characters"] > 0

    # Files and database content are gone.
    assert not (storage / "candidates" / cid).exists()
    with SessionLocal() as db:
        assert db.query(ExtractedProfile).filter_by(candidate_id=uuid.UUID(cid)).count() == 0
        assert db.query(InterviewAnalysis).filter_by(candidate_id=uuid.UUID(cid)).count() == 0
        assert db.query(EvaluationScore).filter_by(candidate_id=uuid.UUID(cid)).count() == 0
    detail = client.get(f"{API}/candidates/{cid}").json()
    assert detail["status"] == "erased" and detail["erased_at"]
    assert detail["cv_text"] is None and detail["extracted_profile"] is None
    assert detail["interview_analysis"] is None and detail["evaluation"] is None
    assert client.get(f"{API}/candidates/{cid}/evaluation").status_code == 404

    # The audit trail survives and stays linked to the code.
    history = client.get(f"{API}/candidates/{cid}/history").json()
    assert history_before | {"candidate_erased"} <= {r["action"] for r in history}
    erased = next(r for r in history if r["action"] == "candidate_erased")
    assert erased["reason"] == REASON and erased["actor"] == "reviewer"
    assert set(ev_ids) <= set(erased["after"]["erased_entity_ids"])
    logs = client.get(f"{API}/audit-logs", params={"entity_id": ev_ids[0]}).json()
    assert logs and all(row["candidate_code"] == code for row in logs)

    # No candidate content is left in the audit log.
    with SessionLocal() as db:
        dump = " ".join(str((a.before, a.after)) for a in db.query(AuditLog).all())
    assert "Stock tracker" not in dump and "hızlandırır" not in dump


def test_erased_candidate_is_read_only(client, storage):
    c = _full_candidate(client)
    cid = c["id"]
    assert _erase(client, cid, c["anonymized_code"]).status_code == 200
    assert _erase(client, cid, c["anonymized_code"]).status_code == 410
    assert client.post(f"{API}/candidates/{cid}/parse-cv", data={"cv_text": CV_TEXT}).status_code == 410
    assert client.post(f"{API}/candidates/{cid}/analyze-interview", data={"transcript_text": TRANSCRIPT}).status_code == 410
    assert client.post(f"{API}/candidates/{cid}/score", json={"ratings": {"cv": CV}}).status_code == 410
    assert client.patch(f"{API}/candidates/{cid}/override", json={
        "component_id": "cv", "criterion_id": "projects", "human_final_score": 10, "reason": REASON}).status_code == 410
    assert client.get(f"{API}/candidates/{cid}/interview-media").status_code == 410
    row = next(r for r in client.get(f"{API}/candidates").json() if r["id"] == cid)
    assert row["status"] == "erased" and row["total_indicative_score"] is None and not row["has_cv"]


def test_code_is_never_reused(client, storage):
    c = _full_candidate(client)
    _erase(client, c["id"], c["anonymized_code"])
    new = client.post(f"{API}/candidates", json={"consent_verified": True}).json()
    assert new["anonymized_code"] != c["anonymized_code"]
    assert client.post(f"{API}/candidates", json={"consent_verified": True,
                                                  "anonymized_code": c["anonymized_code"]}).status_code == 409


@pytest.mark.parametrize("body,status", [
    ({"anonymized_code": "CAND-999", "reason": REASON}, 422),   # confirmation does not match
    ({"reason": REASON}, 422),
    ({"anonymized_code": "__CODE__", "reason": "too short"}, 422),
])
def test_erasure_needs_confirmation_and_reason(client, storage, body, status):
    c = client.post(f"{API}/candidates", json={"consent_verified": True}).json()
    body = {k: (c["anonymized_code"] if v == "__CODE__" else v) for k, v in body.items()}
    assert client.request("DELETE", f"{API}/candidates/{c['id']}", json=body).status_code == status
    assert client.get(f"{API}/candidates/{c['id']}").json()["status"] != "erased"


def test_only_hr_reviewers_can_erase(anon, admin_headers, client, storage):
    c = client.post(f"{API}/candidates", json={"consent_verified": True}).json()
    body = {"anonymized_code": c["anonymized_code"], "reason": REASON}
    assert anon.request("DELETE", f"{API}/candidates/{c['id']}", json=body).status_code == 401
    assert anon.request("DELETE", f"{API}/candidates/{c['id']}", json=body, headers=admin_headers).status_code == 403


def test_unknown_candidate(client):
    r = client.request("DELETE", f"{API}/candidates/{uuid.uuid4()}", json={"anonymized_code": "CAND-001", "reason": REASON})
    assert r.status_code == 404

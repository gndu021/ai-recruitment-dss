"""Reviewer study: loading, counterbalanced plan, participant API, erasure, analysis."""
from collections import Counter

import pytest
from sqlalchemy import select

from app import config
from app.auth import hash_password
from app.database import SessionLocal
from app.models import Candidate, TrialSession, User, UserRole
from app.trial import load_candidates, plan, trial_code
from conftest import API, PASSWORD, login
from evaluation.trial_analysis import (agreement, apply_interruptions, band, cohen_kappa, pooled_kappa, review_time,
                                       run, sus_score, weighted_kappa)

IDS = ["CV-001", "CV-011", "CV-031", "CV-036"]
CODES = [trial_code(i) for i in IDS]
PARTICIPANTS = ["p01", "p02", "p03", "p04"]
CV_RATINGS = {"technical_skills": 60, "projects": 70, "experience": "confirmed_absent", "education": 70,
              "certificates": None, "evidence_clarity": 60}
IV_RATINGS = {"technical_accuracy": 70, "problem_solving": 60, "software_fundamentals": 60, "explanation_clarity": 70}


@pytest.fixture(scope="module")
def study(app_client, tmp_path_factory):
    original = config.STORAGE_PATH
    config.STORAGE_PATH = tmp_path_factory.mktemp("trial-storage")
    with SessionLocal() as db:
        for name in PARTICIPANTS + ["p05"]:
            if not db.scalar(select(User).where(User.username == name)):
                db.add(User(username=name, role=UserRole.hr_reviewer, password_hash=hash_password(PASSWORD)))
        db.commit()
        load_candidates(db, IDS)
        plan(db, PARTICIPANTS, CODES)
    yield app_client
    config.STORAGE_PATH = original


def test_trial_codes():
    assert trial_code("CV-011") == "CAND-9011" and trial_code("CV-001") == "CAND-9001"


def test_loaded_candidates_have_cv_recording_and_analysis(study):
    with SessionLocal() as db:
        for code in CODES:
            c = db.scalar(select(Candidate).where(Candidate.anonymized_code == code))
            assert c.cv_text and c.extracted_profile and c.interview_analysis.rubric_observations
            assert (config.STORAGE_PATH / c.interview_media_path).is_file()
        assert load_candidates(db, IDS) == []                      # re-running adds nothing


def test_plan_is_counterbalanced(study):
    with SessionLocal() as db:
        sessions = db.scalars(select(TrialSession)).all()
        rows = [(s.participant.username, s.candidate.anonymized_code, s.condition, s.position) for s in sessions
                if s.participant.username in PARTICIPANTS]
    assert len(rows) == 16
    per_participant = Counter((p, c) for p, _, c, _ in rows)
    assert all(per_participant[(p, cond)] == 2 for p in PARTICIPANTS for cond in ("assisted", "unassisted"))
    per_candidate = Counter((code, cond) for _, code, cond, _ in rows)
    assert all(per_candidate[(code, cond)] == 2 for code in CODES for cond in ("assisted", "unassisted"))
    firsts = Counter(cond for _, _, cond, pos in rows if pos == 1)
    assert firsts["assisted"] == firsts["unassisted"] == 2        # order balanced


def _sessions(client, user):
    headers = login(client, user)
    return headers, client.get(f"{API}/trial/sessions", headers=headers).json()


def test_participant_flow_and_visibility(study):
    headers, sessions = _sessions(study, "p01")
    assert [s["position"] for s in sessions] == [1, 2, 3, 4]
    assisted = next(s for s in sessions if s["condition"] == "assisted")
    unassisted = next(s for s in sessions if s["condition"] == "unassisted")

    before = study.get(f"{API}/trial/sessions/{assisted['id']}", headers=headers).json()
    assert before["status"] == "not_started" and before["candidate"]["cv_text"] is None

    for s in (assisted, unassisted):
        assert study.post(f"{API}/trial/sessions/{s['id']}/start", headers=headers).json()["status"] == "in_progress"
    view_a = study.get(f"{API}/trial/sessions/{assisted['id']}", headers=headers).json()["candidate"]
    view_u = study.get(f"{API}/trial/sessions/{unassisted['id']}", headers=headers).json()["candidate"]
    assert view_a["extracted_profile"] and view_a["interview_analysis"] and view_a["evaluation"] is None
    assert view_u["cv_text"] and view_u["has_interview_media"]
    assert view_u["extracted_profile"] is None and view_u["interview_analysis"] is None and view_u["evaluation"] is None

    url = f"{API}/trial/sessions/{assisted['id']}/submit"
    assert study.post(url, headers=headers, json={"ratings": {"cv": CV_RATINGS}}).status_code == 422
    r = study.post(url, headers=headers, json={"ratings": {"cv": CV_RATINGS, "interview": IV_RATINGS}})
    assert r.status_code == 200 and r.json()["status"] == "submitted"
    assert study.post(url, headers=headers, json={"ratings": {"cv": CV_RATINGS, "interview": IV_RATINGS}}).status_code == 409
    with SessionLocal() as db:
        s = db.get(TrialSession, __import__("uuid").UUID(assisted["id"]))
        assert s.duration_sec >= 0 and s.result["components"]["interview"] is not None
        c = db.scalar(select(Candidate).where(Candidate.anonymized_code == assisted["anonymized_code"]))
        assert not c.evaluations                                  # the real evaluation is untouched


def test_sessions_are_private_and_reviewer_only(study, admin_headers):
    _, sessions = _sessions(study, "p01")
    other, _ = _sessions(study, "p02")
    assert study.get(f"{API}/trial/sessions/{sessions[0]['id']}", headers=other).status_code == 404
    assert study.get(f"{API}/trial/sessions", headers=admin_headers).status_code == 403
    headers, mine = _sessions(study, "p03")
    not_started = next(s for s in mine if s["status"] == "not_started")
    assert study.post(f"{API}/trial/sessions/{not_started['id']}/submit", headers=headers,
                      json={"ratings": {"cv": CV_RATINGS, "interview": IV_RATINGS}}).status_code == 409


def test_plan_refuses_bad_input(study):
    with SessionLocal() as db:
        with pytest.raises(SystemExit):
            plan(db, ["p01"], CODES)                 # already planned
        with pytest.raises(SystemExit):
            plan(db, ["p05"], CODES[:3])             # odd number of candidates


def test_erasure_removes_trial_sessions(study, reviewer_headers):
    with SessionLocal() as db:
        c = db.scalar(select(Candidate).where(Candidate.anonymized_code == CODES[-1]))
        cid, n = str(c.id), db.query(TrialSession).filter_by(candidate_id=c.id).count()
    assert n == 4
    r = study.request("DELETE", f"{API}/candidates/{cid}", headers=reviewer_headers,
                      json={"anonymized_code": CODES[-1], "reason": "Study candidate removed after the pilot."})
    assert r.status_code == 200 and r.json()["removed"]["trial_sessions"] == 4
    with SessionLocal() as db:
        assert db.query(TrialSession).filter_by(candidate_id=__import__("uuid").UUID(cid)).count() == 0


# --- analysis ---------------------------------------------------------------------------------
def test_band_mapping():
    assert [band(v) for v in (0, 20, 21, 50, 51, 80, 81, 100)] == ["0-20", "0-20", "21-50", "21-50", "51-80",
                                                                  "51-80", "81-100", "81-100"]
    assert band("confirmed_absent") == "0-20" and band(None) == "not_verified"


def test_kappa_values():
    assert cohen_kappa([("a", "a"), ("b", "b")]) == 1.0
    # Classic 2x2 example: po = 0.7, pe = 0.5 -> kappa 0.4
    pairs = [("y", "y")] * 20 + [("y", "n")] * 5 + [("n", "y")] * 10 + [("n", "n")] * 15
    assert cohen_kappa(pairs) == pytest.approx(0.4)
    assert pooled_kappa([("x", "x")]) is None                      # no variation: undefined
    assert weighted_kappa([("0-20", "21-50"), ("51-80", "51-80"), ("81-100", "81-100")]) > \
        pooled_kappa([("0-20", "21-50"), ("51-80", "51-80"), ("81-100", "81-100")])


def test_agreement_and_time_from_sessions():
    def s(p, c, cond, minutes, tech):
        return {"participant": p, "candidate": c, "condition": cond, "duration_sec": minutes * 60,
                "ratings": {"cv": {"technical_skills": tech, "projects": 90}}}
    sessions = [s("p1", "A", "assisted", 10, 70), s("p2", "A", "assisted", 12, 75),
                s("p1", "B", "unassisted", 20, 30), s("p2", "B", "unassisted", 16, 90)]
    a = agreement(sessions, "assisted")
    assert a["pair_items"] == 2 and a["exact_agreement"] == 1.0
    u = agreement(sessions, "unassisted")
    assert u["exact_agreement"] == 0.5
    t = review_time(sessions)
    assert t["participants_with_both"] == 2
    assert t["reduction_pct"] == pytest.approx(100 * (18 - 11) / 18, abs=0.01)


def test_sus_score():
    assert sus_score({f"sus{i}": 3 for i in range(1, 11)}) == 50
    best = {f"sus{i}": (5 if i % 2 else 1) for i in range(1, 11)}
    assert sus_score(best) == 100
    assert sus_score({"sus1": 3}) is None


def test_interruptions_are_subtracted(tmp_path):
    f = tmp_path / "breaks.csv"
    f.write_text("participant,candidate,minutes\np1,A,2\n", encoding="utf-8")
    sessions = apply_interruptions([{"participant": "p1", "candidate": "A", "condition": "assisted",
                                     "duration_sec": 600, "ratings": None}], f)
    assert sessions[0]["duration_sec"] == 480 and sessions[0]["interruption_min"] == 2
    assert run(sessions)["interruptions_subtracted"] == [{"participant": "p1", "candidate": "A", "minutes": 2.0}]


def test_loader_audit_rows_describe_what_was_loaded(study):
    from app.models import AuditLog
    with SessionLocal() as db:
        c = db.scalar(select(Candidate).where(Candidate.anonymized_code == CODES[1]))
        cv = db.query(AuditLog).filter_by(entity_id=str(c.extracted_profile.id), action="cv_parsed").one()
        iv = db.query(AuditLog).filter_by(entity_id=str(c.interview_analysis.id), action="interview_analyzed").one()
    assert cv.after["warnings"] == [w["code"] for w in c.extracted_profile.warnings]
    assert iv.after["source"] == "recording" and iv.after["stt_cache"] is True and "segments_flagged" in iv.after

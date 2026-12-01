"""Evidence linking, explainability and reliability report (evaluation/explainability_report.py).

project_guide.md 7.2 item 4 sets a 100 % target for evidence linking; those checks are hard
floors. Recording-path numbers depend on Whisper and the speaker heuristic: they are regression
floors (raise them when results improve, never lower them).
"""
import pytest

from app import config
from evaluation.explainability_report import check_observations, db_section, run

AUDIO = f"recording_{config.OPENAI_STT_MODEL}"


@pytest.fixture(scope="module")
def report():
    return run("reference")


def test_every_cv_quote_is_grounded(report):
    for ds, by_extractor in report["cv"].items():
        for extractor, m in by_extractor.items():
            assert m["source_refs"] > 1000, (ds, extractor)
            assert m["grounded_share"] == 1.0, (ds, extractor, m["grounding_failures"])
            assert m["claim_warning_evidence_share"] == 1.0, (ds, extractor)


def test_every_interview_observation_is_linked(report):
    for src, m in report["interview"].items():
        assert m["observations"] > 50 and m["linked_share"] == 1.0, src
        assert m["from_interviewer_speech"] == 0, src
    text = report["interview"]["text_transcript"]
    assert text["seek_ok_share"] == 1.0 and text["answers_covered_share"] == 1.0
    assert text["quote_fidelity_mean"] == 1.0


def test_recording_path_regression_floors(report):
    m = report["interview"][AUDIO]
    assert m["seek_ok_share"] >= 0.98
    assert m["answers_covered_share"] >= 0.94
    assert m["quote_fidelity_mean"] >= 0.93
    # A partly mislabelled answer must at least be flagged for speaker review in the transcript.
    assert all(a["flagged_in_transcript"] for a in m["answers_missed"])


def test_every_score_row_is_explained(report):
    for treatment, m in report["scores"].items():
        assert m["explained_share"] == 1.0, treatment
    assert report["scores"]["A"]["statuses"].get("not_verified", 0) > 0
    assert report["scores"]["B"]["final_scores"] == report["scores"]["B"]["candidates"]


def test_broken_links_are_detected():
    truth = {"candidate": "X", "duration_sec": 20.0, "segments": [
        {"start_sec": 0.0, "end_sec": 4.0, "speaker": "interviewer", "text": "Indeks ne işe yarar?", "question_id": "q1"},
        {"start_sec": 5.0, "end_sec": 9.0, "speaker": "candidate", "text": "Aramayı hızlandırır.", "question_id": "q1"}]}
    segs = [{**s, "uncertainty_reasons": []} for s in truth["segments"]]
    obs = {"criterion_id": "c", "observation": "", "matched_keywords": [], "uncertainty_flag": False,
           "uncertainty_reasons": []}
    good = {**obs, "timestamp_start": 5.0, "timestamp_end": 9.0, "evidence_quote": "Aramayı hızlandırır."}
    paraphrase = {**good, "evidence_quote": "Index speeds up search."}
    late = {**good, "timestamp_start": 30.0, "timestamp_end": 31.0}
    rows = check_observations({"transcript_segments": segs, "rubric_observations": [good, paraphrase, late]},
                              truth)["rows"]
    assert [r["linked"] for r in rows] == [True, False, False]
    assert rows[0]["seek_ok"] and not rows[2]["seek_ok"]


def test_reviewer_activity_from_database(app_client):
    out = db_section()
    assert {"override_rate", "not_verified_share", "absence_confirmations_logged"} <= set(out)
    if out["criterion_scores"]:
        assert 0 <= out["override_rate"] <= 1

"""IE dataset v2 integrity: 40 Turkish CVs, 12 matched interviews, recordings and timing."""
import importlib.util
import json

import pytest

from app import config
from app.modules.interview_analyzer import parse_transcript

DATASET = config.ROOT / "sample_data" / "ie_dataset_v2"
INTERVIEWS = DATASET / "interviews"
CV_IDS = [f"CV-{n:03d}" for n in range(1, 41)]
SCRIPTS = sorted((INTERVIEWS / "scripts").glob("*.json"))
KEY = json.loads((INTERVIEWS / "answer_key.json").read_text(encoding="utf-8"))


def _load_generator():
    spec = importlib.util.spec_from_file_location("extract_sources", DATASET / "generator" / "extract_sources.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cv_files_complete():
    assert sorted(p.stem for p in (DATASET / "cv_pdf").glob("*.pdf")) == CV_IDS
    assert sorted(p.stem for p in (DATASET / "cv_txt").glob("*.txt")) == CV_IDS
    for cid in CV_IDS:
        assert f"{cid} / 040" in (DATASET / "cv_txt" / f"{cid}.txt").read_text(encoding="utf-8")


def test_cv_text_is_reproducible_from_pdf():
    pdfplumber = pytest.importorskip("pdfplumber")
    gen = _load_generator()
    with pdfplumber.open(DATASET / "source" / "cvs.pdf") as pdf:
        for index in (0, 1, 4):   # sidebar, two-column and three-column layouts
            expected = (DATASET / "cv_txt" / f"CV-{index + 1:03d}.txt").read_text(encoding="utf-8")
            assert gen.page_text(pdf.pages[index]) == expected


def test_twelve_interviews_match_cvs_and_answer_key():
    candidates = [json.loads(p.read_text(encoding="utf-8"))["candidate"] for p in SCRIPTS]
    assert len(candidates) == 12 and set(candidates) <= set(CV_IDS)
    assert {t["candidate"] for t in KEY["targets"]} == set(candidates)


def test_answer_key_is_consistent():
    assert [q["id"] for q in KEY["questions"]] == ["q1", "q2", "q3", "q4"]
    assert all(q["expected_tr"] for q in KEY["questions"])
    assert abs(sum(KEY["scoring_model"]["dimensions"].values()) - 1) < 1e-9
    assert abs(sum(v for k, v in KEY["final_score_model"].items() if k != "rule") - 1) < 1e-9
    assert KEY["scoring_model"]["bands"] == ["0-20", "21-50", "51-80", "81-100"]
    for t in KEY["targets"]:
        lo, hi = t["target_range"]
        assert 0 <= lo < hi <= 100
        assert t["scenario"] in {"strong", "partial", "off_topic", "valid_alternative"}


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.stem)
def test_script_asks_fixed_questions_in_order(path):
    script = json.loads(path.read_text(encoding="utf-8"))
    asked = [t["question_id"] for t in script["turns"] if t["speaker"] == "interviewer" and t["question_id"]
             and "_" not in t["question_id"]]
    assert asked == ["q1", "q2", "q3", "q4"]
    texts = {q["id"]: q["text_tr"] for q in KEY["questions"]}
    for turn in script["turns"]:
        assert not turn["text"].startswith(("MÜLAKATÇI", "ADAY"))   # labels are not voiced
        if turn["speaker"] == "interviewer" and turn["question_id"] in texts:
            assert turn["text"] == texts[turn["question_id"]]


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.stem)
def test_recording_timing_and_transcript(path):
    script = json.loads(path.read_text(encoding="utf-8"))
    cid = script["candidate"]
    timing = json.loads((INTERVIEWS / "timing" / f"{cid}.json").read_text(encoding="utf-8"))
    audio = INTERVIEWS / "audio" / f"{cid}.mp3"
    assert audio.stat().st_size > 100_000

    segs = timing["segments"]
    assert [s["text"] for s in segs] == [t["text"] for t in script["turns"]]
    assert all(s["start_sec"] < s["end_sec"] for s in segs)
    assert all(a["end_sec"] < b["start_sec"] for a, b in zip(segs, segs[1:]))
    assert timing["duration_sec"] >= segs[-1]["end_sec"]

    parsed = parse_transcript((INTERVIEWS / "transcripts" / f"{cid}.txt").read_text(encoding="utf-8"))
    assert [p["text"] for p in parsed] == [s["text"] for s in segs]
    assert [p["speaker"].lower() for p in parsed] == [s["speaker"] for s in segs]
    assert all(abs(p["start_sec"] - int(s["start_sec"])) < 1e-9 for p, s in zip(parsed, segs))


def test_manifest_matches_recordings():
    manifest = json.loads((INTERVIEWS / "audio" / "manifest.json").read_text(encoding="utf-8"))
    for path in SCRIPTS:
        assert path.stem in manifest["recordings"]

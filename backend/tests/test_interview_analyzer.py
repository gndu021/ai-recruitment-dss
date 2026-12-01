from app import config
from app.modules.interview_analyzer import analyze_interview
from app.modules.scoring_engine import flatten_criteria, load_scoring_model
from app.schemas.interview import InterviewAnalysisData

TRANSCRIPT = (config.SAMPLE_DATA / "interviews" / "interview_01.txt").read_text()
rubric = {"criteria": flatten_criteria(load_scoring_model(config.SCORING_MODEL_PATH))}


def test_contract_and_evidence_links():
    res = analyze_interview(TRANSCRIPT, rubric)
    InterviewAnalysisData.model_validate(res)
    segs = {s["start_sec"]: s for s in res["transcript_segments"]}
    assert res["rubric_observations"]
    for obs in res["rubric_observations"]:
        seg = segs[obs["timestamp_start"]]
        assert obs["evidence_quote"] == seg["text"]
        assert obs["timestamp_end"] == seg["end_sec"]
        assert obs["question_id"].startswith("q")
        assert obs["requires_human_review"] is True


def test_hedged_answer_flagged_uncertain():
    res = analyze_interview(TRANSCRIPT, rubric)
    hedged = [o for o in res["rubric_observations"] if "not totally sure" in o["evidence_quote"]]
    assert hedged and all(o["uncertainty_flag"] for o in hedged)


def test_every_candidate_answer_has_an_observation():
    res = analyze_interview(TRANSCRIPT, rubric)
    answered = {s["start_sec"] for s in res["transcript_segments"] if s["speaker"].lower() == "candidate"}
    assert answered == {o["timestamp_start"] for o in res["rubric_observations"]}


def test_turkish_speakers_and_short_timestamps():
    from app.modules.interview_analyzer import parse_transcript
    segs = parse_transcript("[00:05] Görüşmeci: Index nedir?\n[01:02:03] Aday: Aramayı hızlandırır.\n[00:09] Moderator: not")
    assert [(s["start_sec"], s["speaker"]) for s in segs] == [(5.0, "interviewer"), (3723.0, "candidate"),
                                                                 (9.0, "Moderator")]


# --- keyword matching: whole words, spacing/hyphen/case-insensitive -------------------------
import pytest  # noqa: E402

from app.modules.interview_analyzer.analyzer import _keyword_hits  # noqa: E402


@pytest.mark.parametrize("text,keyword", [
    ("veri tabanı kullanırım", "veritabanı"),      # compound written apart (speech-to-text)
    ("veritabanı kullanırım", "veri tabanı"),      # ... or together
    ("O 1 erişim", "O(1)"), ("o1 zamanda", "O(1)"), ("O(1) zamanda", "O(1)"),
    ("tradeoff var", "trade-off"), ("trade off var", "trade-off"),
    ("hashmap seçerim", "hash map"), ("Hash-Map seçerim", "hash map"),
    ("İNDEX ekleriz", "index"), ("API'si hazır", "api"), ("CI/CD hattı", "CI"),
    ("transeksiyon içinde", "transeksiyon"),
])
def test_keyword_matches_spelling_variants(text, keyword):
    assert _keyword_hits(text, [keyword]) == [keyword]


@pytest.mark.parametrize("text,keyword", [
    ("digit ve gitignore", "git"),                  # never inside another word
    ("indexing yaparız", "index"),                  # no stemming (same as before)
    ("veri ile tabanı", "veritabanı"),              # words must be adjacent
    ("loglama", "log"),
])
def test_keyword_needs_whole_words(text, keyword):
    assert _keyword_hits(text, [keyword]) == []


def test_rubric_lists_turkish_spellings_of_transaction():
    kw = next(c for c in flatten_criteria(load_scoring_model(config.SCORING_MODEL_PATH))
              if c["id"] == "technical_accuracy")["keywords"]
    assert {"transaction", "transaksiyon", "transeksiyon"} <= set(kw)

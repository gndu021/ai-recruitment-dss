"""Interview audio pipeline: ffmpeg preparation, Whisper adapter, speaker turns, STT regression floors."""
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from app import config
from app.modules.interview_analyzer import (AudioError, SttError, analyze_segments, prepare_audio, transcribe,
                                            transcribe_file, whisper_to_segments)
from app.modules.interview_analyzer.turns import _attach_punctuation
from app.modules.scoring_engine import flatten_criteria, load_scoring_model
from evaluation.stt_baseline import edit_distance, evaluate, load_cases, normalise

INTERVIEWS = config.SAMPLE_DATA / "ie_dataset_v2" / "interviews"
SAMPLE_AUDIO = INTERVIEWS / "audio" / "CV-001.mp3"
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def _words(spec):
    """spec: [(word, start, end)] -> Whisper word dicts."""
    return [{"word": w, "start": s, "end": e} for w, s, e in spec]


def _raw(text, spec, logprob=-0.2):
    words = _words(spec)
    return {"text": text, "words": words,
            "segments": [{"start": words[0]["start"], "end": words[-1]["end"], "avg_logprob": logprob}]}


# Interviewer greets and asks; candidate answers; candidate's 2nd answer is merged with the next
# question (short pause); closing remarks without questions.
CONVERSATION = _raw(
    "Merhaba, hoş geldin. Hangi yapıyı seçersin? Hash map seçerim. Erişim sabit zamanlı. "
    "Peki indeks ne işe yarar? Aramayı hızlandırır. Neden önemli? Teşekkürler. Ben teşekkür ederim.",
    [("Merhaba", 0.0, 0.5), ("hoş", 0.6, 0.8), ("geldin", 0.8, 1.2), ("Hangi", 1.5, 1.8), ("yapıyı", 1.8, 2.2),
     ("seçersin", 2.2, 2.8),
     ("Hash", 3.6, 3.9), ("map", 3.9, 4.1), ("seçerim", 4.1, 4.6), ("Erişim", 5.0, 5.4), ("sabit", 5.4, 5.7),
     ("zamanlı", 5.7, 6.2),
     ("Peki", 8.6, 8.9), ("indeks", 8.9, 9.3), ("ne", 9.3, 9.4), ("işe", 9.4, 9.6), ("yarar", 9.6, 10.0),
     ("Aramayı", 10.8, 11.3), ("hızlandırır", 11.3, 12.0),
     ("Neden", 13.2, 13.5), ("önemli", 13.5, 14.0),
     ("Teşekkürler", 16.5, 17.2), ("Ben", 19.5, 19.7), ("teşekkür", 19.7, 20.1), ("ederim", 20.1, 20.5)])


def test_punctuation_is_recovered_from_text():
    words = _attach_punctuation("CV'indeki proje? Evet, hazırım.",
                                _words([("CV", 0, 1), ("indeki", 1, 2), ("proje", 2, 3), ("Evet", 3, 4),
                                        ("hazırım", 4, 5)]))
    assert [w["word"] for w in words] == ["CV", "indeki", "proje?", "Evet,", "hazırım."]


def test_speaker_turns_from_pauses_and_questions():
    segs = whisper_to_segments(CONVERSATION)
    assert [(s["speaker"], s["text"]) for s in segs] == [
        ("interviewer", "Merhaba, hoş geldin. Hangi yapıyı seçersin?"),
        ("candidate", "Hash map seçerim. Erişim sabit zamanlı."),
        ("interviewer", "Peki indeks ne işe yarar?"),
        ("candidate", "Aramayı hızlandırır."),
        ("interviewer", "Neden önemli?"),
        ("candidate", "Teşekkürler."),
        ("interviewer", "Ben teşekkür ederim."),
    ]
    assert all(s["speaker_source"] == "heuristic" for s in segs)
    assert segs[1]["start_sec"] == 3.6 and segs[1]["end_sec"] == 6.2
    # Turns after the last question are only guessed by alternation and must be reviewed.
    assert segs[-1]["uncertainty_reasons"] == ["speaker_inferred_by_alternation"]
    assert segs[1]["uncertainty_reasons"] == []


def test_answer_merged_with_next_question_is_split():
    raw = _raw("Ne kullanırsın? Git kullanırım. Peki branch nedir?",
               [("Ne", 0, 0.3), ("kullanırsın", 0.3, 1.0), ("Git", 1.6, 1.9), ("kullanırım", 1.9, 2.5),
                ("Peki", 3.7, 4.0), ("branch", 4.0, 4.4), ("nedir", 4.4, 4.8)])
    # Short pause before "Peki" (< pause_strong) would merge it with the answer.
    segs = whisper_to_segments(raw)
    assert [(s["speaker"], s["text"]) for s in segs] == [
        ("interviewer", "Ne kullanırsın?"), ("candidate", "Git kullanırım."), ("interviewer", "Peki branch nedir?")]
    assert "turn_split_at_longest_pause" in segs[1]["uncertainty_reasons"]


def test_low_asr_confidence_is_flagged():
    segs = whisper_to_segments(_raw("Merhaba.", [("Merhaba", 0, 1)], logprob=-1.5))
    assert segs[0]["asr_confidence"] < 0.6 and "low_asr_confidence" in segs[0]["uncertainty_reasons"]


def test_segment_uncertainty_reaches_observations():
    rubric = {"criteria": flatten_criteria(load_scoring_model(config.SCORING_MODEL_PATH))}
    segs = whisper_to_segments(CONVERSATION)
    obs = analyze_segments(segs, rubric)["rubric_observations"]
    hash_map = next(o for o in obs if "hash map" in o["matched_keywords"])
    assert hash_map["timestamp_start"] == 3.6 and hash_map["requires_human_review"] is True
    guessed = {**segs[3], "uncertainty_reasons": ["speaker_inferred_by_alternation"]}
    obs = analyze_segments([segs[2], guessed], rubric)["rubric_observations"]
    assert obs and all("speaker_inferred_by_alternation" in o["uncertainty_reasons"] and o["uncertainty_flag"]
                       for o in obs)


def test_turkish_hedges_are_flagged():
    rubric = {"criteria": flatten_criteria(load_scoring_model(config.SCORING_MODEL_PATH))}
    segs = [{"start_sec": 0, "end_sec": 2, "speaker": "interviewer", "text": "Index nedir?"},
            {"start_sec": 2, "end_sec": 6, "speaker": "candidate", "text": "Emin değilim ama indeks aramayı hızlandırır sanırım."}]
    obs = analyze_segments(segs, rubric)["rubric_observations"]
    assert obs and all("hedged_language" in o["uncertainty_reasons"] for o in obs)


class FakeTranscriptions:
    def __init__(self):
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = {k: v for k, v in kwargs.items() if k != "file"}
        return SimpleNamespace(model_dump=lambda: {**CONVERSATION, "usage": {"seconds": 21}})


def _fake_client():
    return SimpleNamespace(audio=SimpleNamespace(transcriptions=FakeTranscriptions()))


def test_transcribe_file_requires_key(tmp_path):
    with pytest.raises(SttError, match="OPENAI_API_KEY"):
        transcribe_file(tmp_path / "x.mp3", api_key=None)


def test_transcribe_file_passes_language_and_prompt():
    client = _fake_client()
    raw = transcribe_file(SAMPLE_AUDIO, api_key=None, prompt="SQL, Git", client=client)
    sent = client.audio.transcriptions.kwargs
    assert sent["language"] == "tr" and sent["prompt"] == "SQL, Git"
    assert sent["response_format"] == "verbose_json" and "word" in sent["timestamp_granularities"]
    assert raw["model"] == "whisper-1" and "usage" not in raw


@needs_ffmpeg
def test_prepare_audio_is_16k_mono_mp3(tmp_path):
    out = prepare_audio(SAMPLE_AUDIO, tmp_path / "out.mp3")
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out)],
        capture_output=True, text=True, check=True).stdout)["streams"][0]
    assert probe["codec_name"] == "mp3" and probe["sample_rate"] == "16000" and probe["channels"] == 1


def test_prepare_audio_missing_file(tmp_path):
    with pytest.raises(AudioError):
        prepare_audio(tmp_path / "missing.mp4", tmp_path / "out.mp3")


@needs_ffmpeg
def test_transcribe_end_to_end_with_fake_whisper():
    segments, raw = transcribe(SAMPLE_AUDIO, api_key=None, client=_fake_client())
    assert segments[0]["speaker"] == "interviewer" and raw["words"]


# --- Evaluation helpers and regression floors (cached Whisper responses, no API key needed) ---

def test_normalise_turkish():
    assert normalise("İndeks, IŞIK ve CV’ndeki API'si!") == ["indeks", "ışık", "ve", "cvndeki", "apısi"]
    assert edit_distance("a b c".split(), "a x c d".split()) == 2


def test_cache_matches_current_stt_settings():
    files = sorted((INTERVIEWS / "asr" / config.OPENAI_STT_MODEL).glob("*.json"))
    assert len(files) == 12
    for f in files:
        raw = json.loads(f.read_text(encoding="utf-8"))
        assert raw["model"] == config.OPENAI_STT_MODEL and raw["language"] == "turkish"
        # Changing the vocabulary prompt requires `python -m evaluation.stt_baseline --transcribe`.
        assert raw["prompt"] == config.STT_VOCABULARY_PROMPT, f.name


def test_stt_regression_floors():
    """Raise these when results improve; never lower them (CLAUDE.md 7)."""
    s = evaluate(load_cases(config.OPENAI_STT_MODEL), config.OPENAI_STT_MODEL)["summary"]
    assert s["wer"] <= 0.055
    assert s["speaker_word_accuracy"] >= 0.955
    assert s["boundary_recall"] >= 0.90 and s["boundary_precision"] >= 0.95
    assert s["turn_start_within_1s"] >= 0.98

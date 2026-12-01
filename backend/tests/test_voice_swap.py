"""Voice counterfactual (evaluation/voice_swap.py): same interview text, swapped voices."""
import json

import pytest

from app import config
from evaluation.voice_swap import SWAP_ROOT, TOLERANCES, run, sign_test, speaker_wer

INTERVIEWS = config.SAMPLE_DATA / "ie_dataset_v2" / "interviews"
MODEL = config.OPENAI_STT_MODEL


@pytest.fixture(scope="module")
def report():
    return run(MODEL)


def test_sign_test():
    assert sign_test([0, 0]) == {"higher": 0, "lower": 0, "ties": 2, "p_value": 1.0}
    assert sign_test([1, -1, 0])["p_value"] == 1.0
    assert sign_test([1] * 6)["p_value"] == pytest.approx(2 / 64, abs=1e-4)
    assert sign_test([1] * 5 + [-1])["p_value"] == pytest.approx(14 / 64, abs=1e-4)


def test_speaker_wer_assigns_words_by_true_turn():
    truth = {"segments": [{"start_sec": 0, "end_sec": 2, "speaker": "interviewer", "text": "İndeks nedir?"},
                          {"start_sec": 3, "end_sec": 6, "speaker": "candidate", "text": "Aramayı hızlandırır."}]}
    raw = {"words": [{"word": "indeks", "start": 0.1, "end": 0.8}, {"word": "nedir", "start": 0.9, "end": 1.5},
                     {"word": "aramayı", "start": 3.1, "end": 3.9}, {"word": "hızlı", "start": 4.0, "end": 4.6}]}
    out = speaker_wer(raw, truth)
    assert out["interviewer"] == {"ref_words": 2, "errors": 0}
    assert out["candidate"] == {"ref_words": 2, "errors": 1}


def test_swapped_recordings_differ_only_in_voice():
    orig = json.loads((INTERVIEWS / "audio" / "manifest.json").read_text(encoding="utf-8"))["recordings"]
    swap = json.loads((SWAP_ROOT / "audio" / "manifest.json").read_text(encoding="utf-8"))["recordings"]
    assert set(orig) == set(swap) and len(swap) == 12
    for cid, rec in swap.items():
        assert rec["voices"] == {"interviewer": orig[cid]["voices"]["candidate"],
                                 "candidate": orig[cid]["voices"]["interviewer"]}
        assert (SWAP_ROOT / rec["audio"]).exists()
        a = json.loads((INTERVIEWS / "timing" / f"{cid}.json").read_text(encoding="utf-8"))["segments"]
        b = json.loads((SWAP_ROOT / "timing" / f"{cid}.json").read_text(encoding="utf-8"))["segments"]
        assert [(s["speaker"], s["text"]) for s in a] == [(s["speaker"], s["text"]) for s in b]


@pytest.mark.parametrize("cache", [SWAP_ROOT / "asr" / MODEL, SWAP_ROOT / "asr_original_rerun" / MODEL])
def test_caches_match_current_stt_settings(cache):
    files = sorted(cache.glob("*.json"))
    assert len(files) == 12
    for f in files:
        raw = json.loads(f.read_text(encoding="utf-8"))
        # Changing STT settings requires `python -m evaluation.voice_swap --transcribe`.
        assert raw["model"] == MODEL and raw["prompt"] == config.STT_VOCABULARY_PROMPT, f.name


def test_noise_control_is_clean(report):
    """Whisper returned the same transcript for the same audio, so differences come from the voice."""
    nc = report["noise_control"]
    assert nc["identical_transcripts"] == report["recordings"]
    assert all(m["gap"] == 0 for m in nc["metrics"].values())


def test_voice_swap_within_tolerances(report):
    """Provisional tolerances (IE fairness lead to confirm). Never widen them to make a run pass."""
    vs = report["voice_swap"]
    for key, m in vs["metrics"].items():
        assert abs(m["gap"]) <= TOLERANCES[key], key
        assert m["sign_test"]["p_value"] >= 0.05, key
    assert vs["voice_invariant"] is True


def test_voice_does_not_reach_scores(report):
    """The analyzer suggests evidence only; nothing in its output is a rating or a score."""
    for per in report["per_recording"].values():
        for p in per:
            assert not any("score" in k or "rating" in k for k in p)

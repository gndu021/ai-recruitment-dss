"""Evaluate speech-to-text + speaker turns against the IE dataset v2 ground-truth timing.

Usage (from /backend):
    python -m evaluation.stt_baseline                  # offline: uses cached Whisper responses
    python -m evaluation.stt_baseline --transcribe     # re-run ffmpeg + Whisper (needs OPENAI_API_KEY)

Cached responses live in sample_data/ie_dataset_v2/interviews/asr/<model>/ so the report is
reproducible without an API key. Ground truth comes from interviews/timing/*.json (exact,
because the recordings were synthesised from the scripts).

Metrics (project_guide.md 7.2 explainability: evidence must point at the right second):
- wer: word error rate on normalised text (Turkish lower-case, punctuation removed)
- turn_start_error_sec: |Whisper start of a turn's first word - true turn start|
- speaker_word_accuracy: share of aligned words attributed to the correct speaker
- boundary precision/recall: predicted speaker changes within +-1.5 s of a true change
"""
import argparse
import difflib
import json
import statistics
import tempfile
from collections import Counter
from pathlib import Path

from app import config
from app.modules.interview_analyzer.turns import whisper_to_segments

from .stats import cluster_bootstrap, fmt_ci, wilson

ROOT = Path(__file__).resolve().parents[2]
INTERVIEWS = ROOT / "sample_data" / "ie_dataset_v2" / "interviews"
DEFAULT_OUT = Path(__file__).resolve().parent / "reports"
BOUNDARY_TOLERANCE_SEC = 1.5


def tr_lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def normalise(text: str) -> list[str]:
    cleaned = "".join(c if c.isalnum() or c.isspace() else ("" if c in "'’" else " ") for c in tr_lower(text))
    return cleaned.split()


def edit_distance(ref: list[str], hyp: list[str]) -> int:
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h))
        prev = cur
    return prev[-1]


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


def _segment_at(segments: list[dict], t: float) -> dict:
    for s in segments:
        if s["start_sec"] <= t <= s["end_sec"]:
            return s
    return min(segments, key=lambda s: min(abs(t - s["start_sec"]), abs(t - s["end_sec"])))


def evaluate_recording(raw: dict, truth: dict) -> dict:
    gt = truth["segments"]
    hyp = whisper_to_segments(raw)

    ref_tokens = [tok for s in gt for tok in normalise(s["text"])]
    hyp_tokens = normalise(raw["text"])
    errors = edit_distance(ref_tokens, hyp_tokens)
    substitutions = Counter()
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ref_tokens, hyp_tokens, autojunk=False).get_opcodes():
        if op == "replace":
            substitutions[(" ".join(ref_tokens[i1:i2]), " ".join(hyp_tokens[j1:j2]))] += 1

    # Word-level alignment with timestamps: ground-truth words (tagged with their turn) vs Whisper words.
    ref_words = [(tok, k, n == 0) for k, s in enumerate(gt) for n, tok in enumerate(normalise(s["text"]))]
    hyp_words = [(tok, w) for w in raw["words"] for tok in normalise(w["word"])]
    matcher = difflib.SequenceMatcher(None, [r[0] for r in ref_words], [h[0] for h in hyp_words], autojunk=False)
    start_errors, speaker_hits, aligned = [], 0, 0
    for block in matcher.get_matching_blocks():
        for d in range(block.size):
            _, turn_idx, first = ref_words[block.a + d]
            word = hyp_words[block.b + d][1]
            aligned += 1
            mid = (word["start"] + word["end"]) / 2
            speaker_hits += _segment_at(hyp, mid)["speaker"] == gt[turn_idx]["speaker"]
            if first:
                start_errors.append(abs(word["start"] - gt[turn_idx]["start_sec"]))

    true_b = [s["start_sec"] for s in gt[1:]]
    pred_b = [s["start_sec"] for s in hyp[1:]]
    tp = sum(any(abs(p - t) <= BOUNDARY_TOLERANCE_SEC for p in pred_b) for t in true_b)
    fp = sum(not any(abs(p - t) <= BOUNDARY_TOLERANCE_SEC for t in true_b) for p in pred_b)
    return {
        "candidate": truth["candidate"], "duration_sec": truth["duration_sec"],
        "ref_words": len(ref_tokens), "word_errors": errors, "wer": round(errors / len(ref_tokens), 4),
        "true_turns": len(gt), "predicted_turns": len(hyp),
        "boundary_tp": tp, "boundary_fp": fp, "boundary_fn": len(true_b) - tp,
        "aligned_words": aligned, "speaker_word_hits": speaker_hits,
        "speaker_word_accuracy": round(speaker_hits / aligned, 4) if aligned else None,
        "turn_start_errors_sec": [round(e, 3) for e in start_errors],
        "turns_without_aligned_first_word": len(gt) - len(start_errors),
        "uncertain_segments": sum(bool(s["uncertainty_reasons"]) for s in hyp),
        "substitutions": substitutions,
    }


def evaluate(cases: list[tuple[dict, dict]], model: str) -> dict:
    per = [evaluate_recording(raw, truth) for raw, truth in cases]
    errors = [e for r in per for e in r["turn_start_errors_sec"]]
    tp, fp, fn = (sum(r[k] for r in per) for k in ("boundary_tp", "boundary_fp", "boundary_fn"))
    subs = sum((r.pop("substitutions") for r in per), Counter())
    return {
        "model": model, "speaker_attribution": "heuristic (turns.whisper_to_segments)",
        "recordings": len(per),
        "summary": {
            "wer": round(sum(r["word_errors"] for r in per) / sum(r["ref_words"] for r in per), 4),
            "speaker_word_accuracy": round(sum(r["speaker_word_hits"] for r in per)
                                           / sum(r["aligned_words"] for r in per), 4),
            "boundary_precision": round(tp / (tp + fp), 4) if tp + fp else None,
            "boundary_recall": round(tp / (tp + fn), 4) if tp + fn else None,
            "turn_start_error_median_sec": round(statistics.median(errors), 3) if errors else None,
            "turn_start_error_p90_sec": round(_percentile(errors, 0.9), 3) if errors else None,
            "turn_start_within_1s": round(sum(e <= 1.0 for e in errors) / len(errors), 4) if errors else None,
            "uncertain_segment_share": round(sum(r["uncertain_segments"] for r in per)
                                             / sum(r["predicted_turns"] for r in per), 4),
        },
        # 95% intervals: recordings resampled for pooled rates; Wilson for boundary and turn counts
        "intervals": {
            "wer": cluster_bootstrap([(r["word_errors"], r["ref_words"]) for r in per]),
            "speaker_word_accuracy": cluster_bootstrap([(r["speaker_word_hits"], r["aligned_words"]) for r in per]),
            "boundary_precision": wilson(tp, tp + fp),
            "boundary_recall": wilson(tp, tp + fn),
            "turn_start_within_1s": wilson(sum(e <= 1.0 for e in errors), len(errors)) if errors else None,
            "uncertain_segment_share": cluster_bootstrap([(r["uncertain_segments"], r["predicted_turns"]) for r in per]),
        },
        "top_substitutions": [{"reference": a, "whisper": b, "count": n} for (a, b), n in subs.most_common(15)],
        "per_recording": per,
    }


def _fmt(v) -> str:
    return "–" if v is None else (f"{v:.1%}" if isinstance(v, float) and v <= 1 else str(v))


def to_markdown(r: dict) -> str:
    s, ci = r["summary"], r.get("intervals", {})
    lines = [f"# STT baseline: {r['model']} + {r['speaker_attribution']}", "",
             f"Recordings: {r['recordings']} (IE dataset v2, synthetic Turkish interviews). "
             "Generated by `python -m evaluation.stt_baseline`.", "",
             "95% intervals: the 12 recordings resampled (bootstrap) for word-level rates, Wilson for counts.", "",
             "| Metric | Value | 95% interval |", "|---|---|---|",
             f"| Word error rate (lower is better) | {_fmt(s['wer'])} | {fmt_ci(ci.get('wer'))} |",
             f"| Speaker attribution, word level | {_fmt(s['speaker_word_accuracy'])} | "
             f"{fmt_ci(ci.get('speaker_word_accuracy'))} |",
             f"| Speaker-change precision (±{BOUNDARY_TOLERANCE_SEC}s) | {_fmt(s['boundary_precision'])} | "
             f"{fmt_ci(ci.get('boundary_precision'))} |",
             f"| Speaker-change recall (±{BOUNDARY_TOLERANCE_SEC}s) | {_fmt(s['boundary_recall'])} | "
             f"{fmt_ci(ci.get('boundary_recall'))} |",
             f"| Turn start error, median / p90 | {s['turn_start_error_median_sec']}s / {s['turn_start_error_p90_sec']}s | – |",
             f"| Turn starts within 1s | {_fmt(s['turn_start_within_1s'])} | {fmt_ci(ci.get('turn_start_within_1s'))} |",
             f"| Segments flagged for speaker review | {_fmt(s['uncertain_segment_share'])} | "
             f"{fmt_ci(ci.get('uncertain_segment_share'))} |", "",
             "## Per recording", "",
             "| Candidate | WER | Speaker acc. | Turns (true/pred) | Missed changes | False changes | Flagged |",
             "|---|---|---|---|---|---|---|"]
    for p in r["per_recording"]:
        lines.append(f"| {p['candidate']} | {_fmt(p['wer'])} | {_fmt(p['speaker_word_accuracy'])} | "
                     f"{p['true_turns']}/{p['predicted_turns']} | {p['boundary_fn']} | {p['boundary_fp']} | "
                     f"{p['uncertain_segments']} |")
    lines += ["", "## Most frequent substitutions (reference → Whisper)", "",
              "| Reference | Whisper | Count |", "|---|---|---|"]
    lines += [f"| {t['reference']} | {t['whisper']} | {t['count']} |" for t in r["top_substitutions"]]
    lines += ["", "Notes: numbers written as words in the script (`on bin`) and transcribed as digits (`10 bin`) "
              "count as errors. Speaker attribution uses pauses and question marks only (no acoustic "
              "diarization); flagged segments need reviewer confirmation.", ""]
    return "\n".join(lines)


def load_cases(model: str, transcribe: bool = False, root: Path = INTERVIEWS,
               cache: Path | None = None) -> list[tuple[dict, dict]]:
    """(raw Whisper response, ground-truth timing) per recording listed in root/audio/manifest.json.

    `cache` defaults to root/asr/<model>; with transcribe=True the recordings are re-sent to
    Whisper and the cache is overwritten.
    """
    manifest = json.loads((root / "audio" / "manifest.json").read_text(encoding="utf-8"))
    cache = cache or root / "asr" / model
    cases = []
    with tempfile.TemporaryDirectory() as tmp:
        for cid in manifest["recordings"]:
            path = cache / f"{cid}.json"
            if transcribe:
                from app.modules.interview_analyzer.audio import prepare_audio
                from app.modules.interview_analyzer.stt import transcribe_file
                audio = prepare_audio(root / "audio" / f"{cid}.mp3", Path(tmp) / f"{cid}.mp3")
                raw = transcribe_file(audio, api_key=config.OPENAI_API_KEY, model=model,
                                      language=config.STT_LANGUAGE, prompt=config.STT_VOCABULARY_PROMPT)
                cache.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            raw = json.loads(path.read_text(encoding="utf-8"))
            truth = json.loads((root / "timing" / f"{cid}.json").read_text(encoding="utf-8"))
            cases.append((raw, truth))
    return cases


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", default=config.OPENAI_STT_MODEL)
    ap.add_argument("--transcribe", action="store_true", help="call Whisper and refresh the cache")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    report = evaluate(load_cases(args.model, args.transcribe), args.model)
    args.out.mkdir(parents=True, exist_ok=True)
    stem = f"stt_baseline_{args.model}"
    (args.out / f"{stem}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (args.out / f"{stem}.md").write_text(to_markdown(report), encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()

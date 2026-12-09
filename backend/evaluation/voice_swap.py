"""Voice counterfactual for the interview pipeline (project_guide.md 3.4: swap voices, check invariance).

The 12 IE dataset v2 interviews were synthesised twice from the same scripts: once with the
original voices (interviewer tr-TR-AhmetNeural, candidate tr-TR-EmelNeural) and once with the voices
swapped (`synthesize_interviews.py --swap-voices --out-dir interviews/voice_swap`). Both versions go
through the production pipeline (ffmpeg -> Whisper -> turns.whisper_to_segments -> analyze_segments)
and the outputs are compared. The words are identical, so any difference comes from the voice.

Usage (from /backend):
    python -m evaluation.voice_swap               # offline: cached Whisper responses
    python -m evaluation.voice_swap --transcribe  # re-send swapped + original recordings to Whisper

Conditions:
- original: interviews/asr/<model>/ (the STT baseline cache)
- rerun:    the original recordings sent to Whisper a second time (voice_swap/asr_original_rerun/).
            This is the noise control: differences between original and rerun are not caused by voice.
- swapped:  voice_swap/asr/<model>/

What can a voice change? Scores cannot be affected directly: the interview score is computed only
from reviewer-entered ratings, and the analyzer produces no ratings. What the voice can change is
what the reviewer sees: the transcript (word errors), who said what (speaker turns), which answers
are flagged for speaker review, and which rubric criteria are hinted as evidence. Those are
measured here, per speaker, against the exact ground truth of each recording.

Tolerances (provisional, to be confirmed by the IE fairness lead): see TOLERANCES.
"""
import argparse
import json
import math
import statistics
from collections import Counter
from pathlib import Path

from app import config
from app.modules.interview_analyzer import analyze_segments, whisper_to_segments
from app.modules.scoring_engine import flatten_criteria, load_scoring_model

from .stats import fmt_pp, paired_bootstrap_gap
from .stt_baseline import INTERVIEWS, _segment_at, edit_distance, evaluate_recording, load_cases, normalise

SWAP_ROOT = INTERVIEWS / "voice_swap"
DEFAULT_OUT = Path(__file__).resolve().parent / "reports"
SPEAKERS = ("candidate", "interviewer")
SPEAKER_REVIEW_REASONS = {"speaker_inferred_by_alternation", "turn_split_at_longest_pause"}
# Largest acceptable swapped-minus-original gap (absolute). Gaps beyond these, or a consistent
# direction across recordings (sign test p < SIGN_TEST_ALPHA), count as a voice effect.
TOLERANCES = {
    "candidate_wer": 0.02,               # 2 percentage points of word error rate on candidate answers
    "speaker_word_accuracy": 0.03,       # 3 points of words attributed to the right speaker
    "evidence_recall": 0.05,             # 5 points of rubric criterion hints found
}
SIGN_TEST_ALPHA = 0.05


def sign_test(diffs: list[float]) -> dict:
    """Exact two-sided sign test on paired differences (ties dropped)."""
    up, down = sum(d > 0 for d in diffs), sum(d < 0 for d in diffs)
    n = up + down
    if n == 0:
        return {"higher": 0, "lower": 0, "ties": len(diffs), "p_value": 1.0}
    k = min(up, down)
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)
    return {"higher": up, "lower": down, "ties": len(diffs) - n, "p_value": round(p, 4)}


def speaker_wer(raw: dict, truth: dict) -> dict:
    """Word error rate per true speaker. Whisper words are assigned to the ground-truth turn that
    contains their midpoint; boundary slips count as errors for both speakers alike."""
    gt = truth["segments"]
    hyp_by_turn: dict[int, list[str]] = {}
    for w in raw["words"]:
        turn = gt.index(_segment_at(gt, (w["start"] + w["end"]) / 2))
        hyp_by_turn.setdefault(turn, []).extend(normalise(w["word"]))
    out = {}
    for spk in SPEAKERS:
        turns = [k for k, s in enumerate(gt) if s["speaker"] == spk]
        ref = [t for k in turns for t in normalise(gt[k]["text"])]
        hyp = [t for k in turns for t in hyp_by_turn.get(k, [])]
        out[spk] = {"ref_words": len(ref), "errors": edit_distance(ref, hyp)}
    return out


def handover_pauses(raw: dict, truth: dict) -> dict:
    """Silence (s) between the last Whisper word of a true turn and the first word of the next one."""
    gt = truth["segments"]
    turn_of = [gt.index(_segment_at(gt, (w["start"] + w["end"]) / 2)) for w in raw["words"]]
    out = {f"{a}->{b}": [] for a, b in (("candidate", "interviewer"), ("interviewer", "candidate"))}
    for w1, w2, t1, t2 in zip(raw["words"], raw["words"][1:], turn_of, turn_of[1:]):
        if t2 == t1 + 1:
            out[f"{gt[t1]['speaker']}->{gt[t2]['speaker']}"].append(round(w2["start"] - w1["end"], 3))
    return out


def _evidence(segments: list[dict], rubric: dict) -> tuple[Counter, Counter]:
    """What the reviewer is shown from candidate turns.

    hints: one per (answer, criterion) with a keyword match, i.e. the criterion hint the reviewer
    sees. Spelling variants of the same idea (`index` / `indeks`) count as the same hint.
    items: (criterion, keyword) pairs, kept to show which keywords change with the voice."""
    obs = analyze_segments(segments, rubric)["rubric_observations"]
    hints = Counter(o["criterion_id"] for o in obs if o["matched_keywords"])
    items = Counter((o["criterion_id"], k) for o in obs for k in o["matched_keywords"])
    return hints, items


def evaluate_pair(raw: dict, truth: dict, rubric: dict) -> dict:
    stt = evaluate_recording(raw, truth)
    stt.pop("substitutions")
    segs = whisper_to_segments(raw)
    reference, ref_items = _evidence([{**s, "uncertainty_reasons": []} for s in truth["segments"]], rubric)
    found, items = _evidence(segs, rubric)
    flagged = {spk: sum(bool(SPEAKER_REVIEW_REASONS & set(s["uncertainty_reasons"])) for s in segs
                        if s["speaker"] == spk) for spk in SPEAKERS}
    return {
        "candidate": truth["candidate"],
        "wer": stt["wer"],
        "speaker_wer": speaker_wer(raw, truth),
        "speaker_word_accuracy": stt["speaker_word_accuracy"],
        "aligned_words": stt["aligned_words"], "speaker_word_hits": stt["speaker_word_hits"],
        "predicted_turns": len(segs),
        "speaker_review_flags": flagged,
        "evidence_reference": sum(reference.values()),
        "evidence_found": sum((found & reference).values()),
        "evidence_extra": sum((found - reference).values()),
        "evidence_items": sorted(f"{c}:{k}" for c, k in items.elements()),
        "keyword_items_found": sum((items & ref_items).values()), "keyword_items_reference": sum(ref_items.values()),
        "handover_pauses": handover_pauses(raw, truth),
        "transcript_text": raw["text"],
    }


def summarise(per: list[dict]) -> dict:
    def ratio(num, den):
        return round(num / den, 4) if den else None

    def wer_of(spk):
        return ratio(sum(p["speaker_wer"][spk]["errors"] for p in per),
                     sum(p["speaker_wer"][spk]["ref_words"] for p in per))

    pauses = {k: [x for p in per for x in p["handover_pauses"][k]] for k in per[0]["handover_pauses"]}
    turns = sum(p["predicted_turns"] for p in per)
    return {
        "candidate_wer": wer_of("candidate"),
        "interviewer_wer": wer_of("interviewer"),
        "speaker_word_accuracy": ratio(sum(p["speaker_word_hits"] for p in per),
                                       sum(p["aligned_words"] for p in per)),
        "speaker_review_flag_share": ratio(sum(sum(p["speaker_review_flags"].values()) for p in per), turns),
        "candidate_turns_flagged": sum(p["speaker_review_flags"]["candidate"] for p in per),
        "evidence_recall": ratio(sum(p["evidence_found"] for p in per), sum(p["evidence_reference"] for p in per)),
        "evidence_extra": sum(p["evidence_extra"] for p in per),
        "keyword_item_recall": ratio(sum(p["keyword_items_found"] for p in per),
                                     sum(p["keyword_items_reference"] for p in per)),
        "handover_pause_median_sec": {k: round(statistics.median(v), 2) for k, v in pauses.items()},
        "handover_pauses_below_2s": {k: sum(x < 2.0 for x in v) for k, v in pauses.items()},
    }


def _per_recording_metric(p: dict, key: str) -> float:
    if key == "candidate_wer":
        w = p["speaker_wer"]["candidate"]
        return w["errors"] / w["ref_words"]
    if key == "evidence_recall":
        return p["evidence_found"] / p["evidence_reference"] if p["evidence_reference"] else 1.0
    return p[key]


def _cluster(p: dict, key: str) -> tuple[float, float]:
    """(numerator, denominator) of a tolerance metric for one recording."""
    if key == "candidate_wer":
        return p["speaker_wer"]["candidate"]["errors"], p["speaker_wer"]["candidate"]["ref_words"]
    if key == "speaker_word_accuracy":
        return p["speaker_word_hits"], p["aligned_words"]
    return p["evidence_found"], p["evidence_reference"]


def compare(base: list[dict], other: list[dict]) -> dict:
    """Paired comparison other - base, per tolerance metric, plus evidence agreement."""
    by_id = {p["candidate"]: p for p in base}
    pairs = [(by_id[o["candidate"]], o) for o in other]
    sb, so = summarise(base), summarise(other)
    metrics = {}
    for key, tol in TOLERANCES.items():
        gap = round(so[key] - sb[key], 4)
        test = sign_test([_per_recording_metric(o, key) - _per_recording_metric(b, key) for b, o in pairs])
        gap_ci = paired_bootstrap_gap([_cluster(b, key) for b, _ in pairs], [_cluster(o, key) for _, o in pairs])
        metrics[key] = {"base": sb[key], "other": so[key], "gap": gap, "gap_ci": gap_ci, "tolerance": tol,
                        "sign_test": test,
                        "within_tolerance": abs(gap) <= tol and test["p_value"] >= SIGN_TEST_ALPHA}
    agree = [len(list((Counter(b["evidence_items"]) & Counter(o["evidence_items"])).elements()))
             / max(len(b["evidence_items"]), len(o["evidence_items"]), 1) for b, o in pairs]
    lost = sum((Counter(b["evidence_items"]) - Counter(o["evidence_items"]) for b, o in pairs), Counter())
    gained = sum((Counter(o["evidence_items"]) - Counter(b["evidence_items"]) for b, o in pairs), Counter())
    return {
        "metrics": metrics,
        "identical_transcripts": sum(b["transcript_text"] == o["transcript_text"] for b, o in pairs),
        "evidence_agreement_mean": round(statistics.mean(agree), 4),
        "evidence_agreement_min": round(min(agree), 4),
        "evidence_lost": dict(lost.most_common()),
        "evidence_gained": dict(gained.most_common()),
        "speaker_review_flag_share": {"base": sb["speaker_review_flag_share"],
                                      "other": so["speaker_review_flag_share"]},
        "voice_invariant": all(m["within_tolerance"] for m in metrics.values()),
    }


def run(model: str, transcribe: bool = False) -> dict:
    rubric = {"criteria": flatten_criteria(load_scoring_model(config.SCORING_MODEL_PATH))}
    sources = {
        "original": {},
        "rerun": {"cache": SWAP_ROOT / "asr_original_rerun" / model},
        "swapped": {"root": SWAP_ROOT},
    }
    conditions = {}
    for name, kw in sources.items():
        cases = load_cases(model, transcribe and name != "original", **kw)
        conditions[name] = [evaluate_pair(raw, truth, rubric) for raw, truth in cases]
    swap_manifest = json.loads((SWAP_ROOT / "audio" / "manifest.json").read_text(encoding="utf-8"))
    orig_manifest = json.loads((INTERVIEWS / "audio" / "manifest.json").read_text(encoding="utf-8"))
    return {
        "model": model,
        "recordings": len(conditions["swapped"]),
        "voices": {"original": next(iter(orig_manifest["recordings"].values()))["voices"],
                   "swapped": next(iter(swap_manifest["recordings"].values()))["voices"]},
        "tolerances": TOLERANCES, "sign_test_alpha": SIGN_TEST_ALPHA,
        "summary": {name: summarise(per) for name, per in conditions.items()},
        "noise_control": compare(conditions["original"], conditions["rerun"]),
        "voice_swap": compare(conditions["original"], conditions["swapped"]),
        "per_recording": {name: [{k: v for k, v in p.items() if k != "transcript_text"} for p in per]
                          for name, per in conditions.items()},
    }


def _pct(v) -> str:
    return "–" if v is None else f"{v:.1%}"


def _pp(v) -> str:
    return f"{v * 100:+.1f} pp"


def to_markdown(r: dict) -> str:
    s, vs, nc = r["summary"], r["voice_swap"], r["noise_control"]
    o, w = s["original"], s["swapped"]
    verdict = ("No voice effect beyond the tolerances." if vs["voice_invariant"]
               else "At least one metric is outside its tolerance (see below).")
    lines = [
        f"# Voice counterfactual: {r['model']} + heuristic speaker turns", "",
        f"Recordings: {r['recordings']} IE dataset v2 interviews, synthesised twice from the same scripts. "
        "Generated by `python -m evaluation.voice_swap`.", "",
        f"- Original voices: interviewer `{r['voices']['original']['interviewer']}`, "
        f"candidate `{r['voices']['original']['candidate']}`",
        f"- Swapped voices: interviewer `{r['voices']['swapped']['interviewer']}`, "
        f"candidate `{r['voices']['swapped']['candidate']}`", "",
        f"**Result:** {verdict}", "",
        "**Scores:** a voice cannot change a score directly. The interview score is computed only from "
        "ratings the reviewer enters; the analyzer suggests evidence and never rates. This test measures "
        "what the reviewer is shown.", "",
        "## Noise control (original recordings sent to Whisper twice)", "",
        f"Identical transcripts: {nc['identical_transcripts']}/{r['recordings']}. "
        "Any difference below is therefore caused by the change of voice, not by run-to-run variation. "
        "The gap interval resamples the 12 paired recordings (bootstrap). The pass/fail column applies the "
        "tolerances to the measured gap; where the interval reaches beyond the tolerance, these 12 recordings "
        "cannot rule out a voice effect of that size, and a larger set of voices is needed to confirm invariance.", "",
        "## Original vs swapped voices", "",
        "| Metric | Original | Swapped | Gap | Gap, 95% interval | Tolerance | Higher / lower / same | Sign test p | OK |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    names = {"candidate_wer": "Word error rate, candidate answers",
             "speaker_word_accuracy": "Words attributed to the right speaker",
             "evidence_recall": "Rubric criterion hints found (vs. exact script)"}
    for key, m in vs["metrics"].items():
        t = m["sign_test"]
        lines.append(f"| {names[key]} | {_pct(m['base'])} | {_pct(m['other'])} | {_pp(m['gap'])} | "
                     f"{fmt_pp(m.get('gap_ci'))} | ±{m['tolerance'] * 100:.0f} pp | {t['higher']} / {t['lower']} / {t['ties']} | "
                     f"{t['p_value']} | {'yes' if m['within_tolerance'] else 'NO'} |")
    lines += [
        "", "Other outputs (no tolerance; reported for transparency):", "",
        "| Output | Original | Swapped |", "|---|---|---|",
        f"| Word error rate, interviewer questions | {_pct(o['interviewer_wer'])} | {_pct(w['interviewer_wer'])} |",
        f"| Turns flagged for speaker review | {_pct(o['speaker_review_flag_share'])} | "
        f"{_pct(w['speaker_review_flag_share'])} |",
        f"| Candidate turns flagged for speaker review | {o['candidate_turns_flagged']} | "
        f"{w['candidate_turns_flagged']} |",
        f"| Exact keyword matches found (vs. exact script) | {_pct(o['keyword_item_recall'])} | "
        f"{_pct(w['keyword_item_recall'])} |",
        f"| Criterion hints not in the exact script | {o['evidence_extra']} | {w['evidence_extra']} |",
        f"| Same evidence items as original (mean / worst recording) | – | "
        f"{_pct(vs['evidence_agreement_mean'])} / {_pct(vs['evidence_agreement_min'])} |",
    ]
    for k in o["handover_pause_median_sec"]:
        lines.append(f"| Pause at speaker change `{k}`, median (count < 2 s) | "
                     f"{o['handover_pause_median_sec'][k]}s ({o['handover_pauses_below_2s'][k]}) | "
                     f"{w['handover_pause_median_sec'][k]}s ({w['handover_pauses_below_2s'][k]}) |")
    lines += ["", "## Evidence that changed with the voice (criterion:keyword, count over all recordings)", "",
              "| Only with original voices | Only with swapped voices |", "|---|---|",
              f"| {', '.join(f'`{k}` ×{n}' for k, n in vs['evidence_lost'].items()) or '–'} | "
              f"{', '.join(f'`{k}` ×{n}' for k, n in vs['evidence_gained'].items()) or '–'} |"]
    lines += ["", "## Per recording (original → swapped)", "",
              "| Candidate | Candidate WER | Speaker acc. | Criterion hints found | Candidate turns flagged |",
              "|---|---|---|---|---|"]
    swapped = {p["candidate"]: p for p in r["per_recording"]["swapped"]}
    for p in r["per_recording"]["original"]:
        q = swapped[p["candidate"]]
        lines.append(
            f"| {p['candidate']} | {_pct(_per_recording_metric(p, 'candidate_wer'))} → "
            f"{_pct(_per_recording_metric(q, 'candidate_wer'))} | {_pct(p['speaker_word_accuracy'])} → "
            f"{_pct(q['speaker_word_accuracy'])} | {p['evidence_found']}/{p['evidence_reference']} → "
            f"{q['evidence_found']}/{q['evidence_reference']} | {p['speaker_review_flags']['candidate']} → "
            f"{q['speaker_review_flags']['candidate']} |")
    lines += [
        "", "## Reading the results", "",
        "- Speaker turns are found from pauses and question marks only. A turn starts after a pause of "
        "at least 2 s, or after a question followed by 0.5 s. A shorter pause where the speaker changes "
        "merges two turns, which are then split and flagged for review. Pause length depends on how "
        "each voice starts and ends its sentences, so the number of flagged turns can change with the "
        "voice even when the attribution stays correct. Flags add reviewer work; they never change a score.",
        "- Criterion hints come from keyword matching on the Whisper transcript (whole words; case, spaces "
        "and hyphens ignored, so `veri tabanı` matches `veritabanı`). They are compared per answer and "
        "criterion, so spelling variants of the same idea (`index` / `indeks`) count as the same hint. How a "
        "voice pronounces an English term can change its spelling: `transaction` read the Turkish way is "
        "written `transeksiyon`. The interview rubric therefore lists the Turkish spellings too (pending "
        "IE review). A missed hint never hides the answer: every candidate answer is shown with its full "
        "quote, and keyword hints must never be read as a checklist.",
        "- A recording whose speaker attribution drops with the voice loses criterion hints too: answers "
        "labelled as interviewer speech are not analysed as candidate answers (see the per-recording table).",
        "- Limits: one Turkish TTS voice pair (the only two Turkish edge-tts voices), synthetic speech, "
        "12 recordings. Accent, age and recording-quality variation are not covered. Repeat with real "
        "consented recordings in the team trial.",
        "- Tolerances are provisional and must be confirmed by the IE fairness lead.", ""]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", default=config.OPENAI_STT_MODEL)
    ap.add_argument("--transcribe", action="store_true",
                    help="re-send the swapped recordings and the original rerun to Whisper")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    report = run(args.model, args.transcribe)
    args.out.mkdir(parents=True, exist_ok=True)
    stem = f"voice_swap_{args.model}"
    (args.out / f"{stem}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (args.out / f"{stem}.md").write_text(to_markdown(report), encoding="utf-8")
    print(json.dumps({"voice_swap": {k: v for k, v in report["voice_swap"].items() if k != "metrics"},
                      **{k: {"gap": m["gap"], "ok": m["within_tolerance"]}
                         for k, m in report["voice_swap"]["metrics"].items()}}, indent=2))


if __name__ == "__main__":
    main()

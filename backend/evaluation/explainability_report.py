"""Evidence linking, explainability and reliability report (project_guide.md 7.2 items 4 and 6).

Item 4 (target 100 %): every generated item or comment must point at a verifiable CV quote or a
valid interview timestamp. Item 6: log how often the system says "not verified", how often
transcription or speaker attribution is uncertain, and how often reviewers override scores.

Usage (from /backend):
    python -m evaluation.explainability_report               # IE datasets, offline (cached LLM/Whisper)
    python -m evaluation.explainability_report --source db   # also reviewer activity in the database

What is checked:
- CV (IE datasets v1 and v2, both extractors): every extracted item and every evidence span quotes
  the raw CV text exactly at char_start/char_end. Warnings that make a claim (e.g. unsupported
  skills, prompt injection) must carry evidence; gap notes (not_verified, needs_clarification)
  describe something missing and cannot quote it, so they are counted separately.
- Interview (12 IE v2 interviews, from the text transcript and from the recording via Whisper):
  every observation's quote is verbatim from the transcript segment at its timestamp, and the
  timestamp lies inside the recording. Against the exact ground-truth timing it is also checked
  that a click on the timestamp lands on the turn the quote comes from, that the quote matches
  what was said, and that it is the candidate's speech (not the interviewer's).
- Scores (reference profiles): every criterion row explains itself (weight, rating, contribution
  or an explicit status) and carries the model version.
"""
import argparse
import difflib
import json
import statistics
from collections import Counter
from pathlib import Path

from app import config
from app.modules.cv_parser import parse_cv, verify_snippets
from app.modules.cv_parser.guard import _refs
from app.modules.interview_analyzer import analyze_interview, analyze_segments, whisper_to_segments
from app.modules.scoring_engine import flatten_criteria, load_scoring_model, score_model

from .cv_baseline import llm_extractor
from .cv_baseline import load_cases as load_cv_cases
from .sensitivity_oat import reference_profiles
from .stats import cluster_bootstrap, fmt_ci, wilson
from .stt_baseline import INTERVIEWS, normalise
from .stt_baseline import load_cases as load_asr_cases

ROOT = Path(__file__).resolve().parents[2]
DATASETS = ("ie_dataset_v1", "ie_dataset_v2")
OUT = Path(__file__).resolve().parent / "reports"
CV_SECTIONS = ("skills", "projects", "education", "experience", "certificates")
# Warnings stating that something is missing: nothing to quote (the field path says what is missing).
GAP_NOTES = {"not_verified", "needs_clarification"}
SEEK_TOLERANCE_SEC = 1.0          # text transcripts round timestamps down to whole seconds
WINDOW_SEC = 5.0                  # ground-truth turns considered around an observation
SPEAKER_REVIEW = {"speaker_inferred_by_alternation", "turn_split_at_longest_pause"}
INTERVIEWER_OVERLAP_SEC = 1.0     # quote span overlapping true interviewer speech by more than this


def _ratio(num, den):
    return round(num / den, 4) if den else None


# --- CV ----------------------------------------------------------------------------------
def cv_evidence(profiles: list[tuple[dict, str]]) -> dict:
    """profiles: (extractor output, raw CV text)."""
    refs = grounded = 0
    items, nv_items = Counter(), Counter()
    sections_nv, fields_nv, fields = Counter(), Counter(), 0
    claims = claims_with_ev = 0
    warnings, gap_notes = Counter(), Counter()
    failures = []
    for profile, text in profiles:
        problems = verify_snippets(profile, text)
        failures += problems
        n = sum(1 for _ in _refs(profile))
        refs += n
        grounded += n - len(problems)
        for s in CV_SECTIONS:
            items[s] += len(profile.get(s, []))
            nv_items[s] += sum(i.get("verification_status") == "not_verified" for i in profile.get(s, []))
        for s, status in profile["section_status"].items():
            sections_nv[s] += status == "not_verified"
        for p in profile.get("projects", []):
            for f, status in p["field_status"].items():
                fields += 1
                fields_nv[f] += status == "not_verified"
        for w in profile.get("warnings", []):
            warnings[w["code"]] += 1
            if w["code"] in GAP_NOTES:
                gap_notes[w["code"]] += 1
            else:
                claims += 1
                claims_with_ev += bool(w.get("evidence"))
    n_cv = len(profiles)
    return {
        "cvs": n_cv,
        "source_refs": refs, "source_refs_grounded": grounded, "grounded_share": _ratio(grounded, refs),
        "grounding_failures": failures[:20],
        "items": dict(items),
        "items_not_verified": dict(nv_items),
        "claim_warnings": claims, "claim_warnings_with_evidence": claims_with_ev,
        "claim_warning_evidence_share": _ratio(claims_with_ev, claims),
        "intervals": {"grounded_share": wilson(grounded, refs), "claim_warning_evidence_share": wilson(claims_with_ev, claims)},
        "gap_notes": dict(gap_notes),
        "warnings_by_code": dict(warnings.most_common()),
        "sections_not_verified_share": {s: _ratio(c, n_cv) for s, c in sections_nv.items()},
        "project_fields_not_verified_share": {f: _ratio(c, fields // 3) for f, c in fields_nv.items()} if fields else {},
    }


def cv_section(llm_rejected: Counter | None = None) -> dict:
    out = {}
    run_llm = llm_extractor()
    for ds in DATASETS:
        cases = load_cv_cases(ROOT / "sample_data" / ds)
        out[ds] = {}
        for name, fn in (("rule_based_v2", parse_cv), (f"llm_v1:{config.OPENAI_LLM_MODEL}", run_llm)):
            out[ds][name] = cv_evidence([(fn(c["text"]), c["text"]) for c in cases])
    return out


def llm_rejections() -> dict:
    """Quotes the LLM returned that could not be found in the CV and were dropped (guard at work)."""
    from app.modules.cv_parser.llm_extractor import extract_cv_llm
    from .cv_baseline import LLM_CACHE
    out = {}
    for ds in DATASETS:
        rejected, total = Counter(), 0
        for c in load_cv_cases(ROOT / "sample_data" / ds):
            _, meta = extract_cv_llm(c["text"], api_key=None, model=config.OPENAI_LLM_MODEL,
                                     cache_dir=LLM_CACHE / config.OPENAI_LLM_MODEL)
            rejected.update(r["section"] for r in meta["rejected"])
            total += 1
        out[ds] = {"cvs": total, "rejected_quotes": sum(rejected.values()), "by_section": dict(rejected)}
    return out


# --- interview ---------------------------------------------------------------------------
def _source_turn(obs: dict, truth: list[dict]) -> dict:
    """Align the quote with what was actually said around its timestamp (ground truth)."""
    lo = obs["timestamp_start"] - WINDOW_SEC
    hi = (obs["timestamp_end"] or obs["timestamp_start"]) + WINDOW_SEC
    window = [k for k, s in enumerate(truth) if s["end_sec"] >= lo and s["start_sec"] <= hi]
    ref = [(tok, k) for k in window for tok in normalise(truth[k]["text"])]
    quote = normalise(obs["evidence_quote"])
    matcher = difflib.SequenceMatcher(None, quote, [r[0] for r in ref], autojunk=False)
    per_turn = Counter()
    for block in matcher.get_matching_blocks():
        for d in range(block.size):
            per_turn[ref[block.b + d][1]] += 1
    aligned = sum(per_turn.values())
    if not aligned:
        return {"turn": None, "aligned_share": 0.0}
    return {"turn": per_turn.most_common(1)[0][0], "aligned_share": aligned / len(quote)}


def _interviewer_overlap(obs: dict, truth: list[dict]) -> float:
    """Seconds of the quote's time span that the ground truth attributes to the interviewer.
    Measured on time, not words: candidates often repeat words of the question."""
    start, end = obs["timestamp_start"], obs["timestamp_end"] or obs["timestamp_start"]
    return sum(max(0.0, min(end, s["end_sec"]) - max(start, s["start_sec"]))
               for s in truth if s["speaker"] == "interviewer")


def check_observations(analysis: dict, truth: dict) -> dict:
    segs, gt, duration = analysis["transcript_segments"], truth["segments"], truth["duration_sec"]
    by_start = {}
    for s in segs:
        by_start.setdefault(s["start_sec"], []).append(s)
    rows = []
    for o in analysis["rubric_observations"]:
        start, end = o["timestamp_start"], o["timestamp_end"]
        linked = (o["evidence_quote"] and 0 <= start <= duration + SEEK_TOLERANCE_SEC
                  and (end is None or start <= end <= duration + SEEK_TOLERANCE_SEC)
                  and any(o["evidence_quote"] in s["text"] for s in by_start.get(start, [])))
        src = _source_turn(o, gt)
        turn = gt[src["turn"]] if src["turn"] is not None else None
        seek_ok = bool(turn) and turn["start_sec"] - SEEK_TOLERANCE_SEC <= start <= turn["end_sec"]
        overlap = _interviewer_overlap(o, gt)
        span = max((end or start) - start, 1e-9)
        rows.append({"linked": bool(linked), "seek_ok": seek_ok, "aligned_share": src["aligned_share"],
                     "candidate_speech": overlap / span < 0.5,
                     "interviewer_words": overlap > INTERVIEWER_OVERLAP_SEC,
                     "speaker_flagged": bool(SPEAKER_REVIEW & set(o["uncertainty_reasons"])),
                     "uncertain": o["uncertainty_flag"],
                     "reasons": o["uncertainty_reasons"], "keyword_match": bool(o["matched_keywords"])})
    # Answers to the interview questions (greeting and closing excluded) that reach the reviewer as
    # an observation covering at least half of the answer's time span.
    answers = []
    for t in gt:
        if t["speaker"] != "candidate" or not t.get("question_id"):
            continue
        need = 0.5 * (t["end_sec"] - t["start_sec"])
        covered = any(min(o["timestamp_end"] or duration, t["end_sec"]) - max(o["timestamp_start"], t["start_sec"])
                      >= need for o in analysis["rubric_observations"])
        # Was the part of the answer labelled as interviewer flagged for speaker review?
        flagged = any(sg["speaker"] != "candidate" and SPEAKER_REVIEW & set(sg.get("uncertainty_reasons", []))
                      and min(sg["end_sec"] or duration, t["end_sec"]) > max(sg["start_sec"], t["start_sec"])
                      for sg in segs)
        answers.append({"covered": covered, "question_id": t["question_id"], "start_sec": t["start_sec"],
                        "text": t["text"][:80], "candidate": truth["candidate"], "flagged_in_transcript": flagged})
    return {"rows": rows, "segments": segs, "answers": answers}


def summarise_interview(results: list[dict]) -> dict:
    rows = [r for res in results for r in res["rows"]]
    segs = [s for res in results for s in res["segments"]]
    reasons = Counter(x for r in rows for x in r["reasons"])
    seg_reasons = Counter(x for s in segs for x in s.get("uncertainty_reasons", []))
    n = len(rows)
    answers = [a for res in results for a in res["answers"]]
    return {
        "answers": len(answers), "answers_covered": sum(a["covered"] for a in answers),
        "answers_covered_share": _ratio(sum(a["covered"] for a in answers), len(answers)),
        "answers_missed": [{k: a[k] for k in ("candidate", "question_id", "start_sec", "text", "flagged_in_transcript")}
                           for a in answers if not a["covered"]],
        "observations": n,
        "linked": sum(r["linked"] for r in rows), "linked_share": _ratio(sum(r["linked"] for r in rows), n),
        "seek_ok_share": _ratio(sum(r["seek_ok"] for r in rows), n),
        "quote_fidelity_mean": round(statistics.mean(r["aligned_share"] for r in rows), 4) if rows else None,
        # 95% intervals: Wilson for counts; answers resampled by recording (bootstrap)
        "intervals": {
            "linked_share": wilson(sum(r["linked"] for r in rows), n),
            "seek_ok_share": wilson(sum(r["seek_ok"] for r in rows), n),
            "answers_covered_share": cluster_bootstrap(
                [(sum(a["covered"] for a in answers if a["candidate"] == c), sum(a["candidate"] == c for a in answers))
                 for c in sorted({a["candidate"] for a in answers})]),
            "quote_fidelity_mean": cluster_bootstrap([(r["aligned_share"], 1) for r in rows]),
        },
        "from_interviewer_speech": sum(not r["candidate_speech"] for r in rows),
        "with_interviewer_words": sum(r["interviewer_words"] for r in rows),
        "with_interviewer_words_flagged": sum(r["interviewer_words"] and r["speaker_flagged"] for r in rows),
        "uncertain_share": _ratio(sum(r["uncertain"] for r in rows), n),
        "no_keyword_match": sum(not r["keyword_match"] for r in rows),
        "observation_reasons": dict(reasons.most_common()),
        "segments": len(segs),
        "segments_low_asr_confidence": seg_reasons.get("low_asr_confidence", 0),
        "segments_speaker_review": sum(bool(SPEAKER_REVIEW & set(s.get("uncertainty_reasons", []))) for s in segs),
    }


def interview_section(rubric: dict) -> dict:
    text, audio = [], []
    for raw, truth in load_asr_cases(config.OPENAI_STT_MODEL):
        cid = truth["candidate"]
        transcript = (INTERVIEWS / "transcripts" / f"{cid}.txt").read_text(encoding="utf-8")
        text.append(check_observations(analyze_interview(transcript, rubric), truth))
        audio.append(check_observations(analyze_segments(whisper_to_segments(raw), rubric), truth))
    return {"text_transcript": summarise_interview(text),
            f"recording_{config.OPENAI_STT_MODEL}": summarise_interview(audio)}


# --- scores ------------------------------------------------------------------------------
def score_section(model: dict) -> dict:
    out = {}
    for treatment in ("A", "B"):
        full, _ = reference_profiles(model, treatment)
        rows = explained = finals = 0
        statuses = Counter()
        for ratings in full.values():
            r = score_model(model, ratings)
            finals += r["total_indicative_score"] is not None
            for comp in r["components"]:
                for b in comp["breakdown"]:
                    rows += 1
                    statuses[b["status"]] += 1
                    ok = b["weight"] is not None and b["status"] in ("scored", "not_verified", "confirmed_absent")
                    if b["status"] == "not_verified":
                        ok = ok and b["score"] is None and b["weighted_contribution"] is None
                    else:
                        ok = ok and b["score"] is not None and b["weighted_contribution"] is not None
                    explained += ok and bool(r["model_version"])
        out[treatment] = {"candidates": len(full), "final_scores": finals, "criterion_rows": rows,
                          "explained_rows": explained, "explained_share": _ratio(explained, rows),
                          "explained_ci": wilson(explained, rows),
                          "statuses": dict(statuses)}
    return out


# --- reviewer activity (database) --------------------------------------------------------
def db_section() -> dict:
    from sqlalchemy import func, select

    from app.database import SessionLocal
    from app.models import AuditLog, EvaluationScore
    with SessionLocal() as db:
        evaluations = db.scalars(select(EvaluationScore)).all()
        crit = [c for ev in evaluations for c in ev.criterion_scores
                if next((x["status"] for x in ev.component_scores if x["component_id"] == c["component_id"]),
                        None) != "missing"]
        actions = dict(db.execute(select(AuditLog.action, func.count()).group_by(AuditLog.action)).all())
        overridden = Counter(f"{c['component_id']}.{c['criterion_id']}" for c in crit if c.get("override"))
    statuses = Counter(c.get("status") for c in crit)
    return {
        "evaluations": len(evaluations),
        "final_scores": sum(ev.total_indicative_score is not None for ev in evaluations),
        "criterion_scores": len(crit),
        "criterion_status": dict(statuses),
        "not_verified_share": _ratio(statuses.get("not_verified", 0), len(crit)),
        "criteria_with_override": sum(overridden.values()),
        "override_rate": _ratio(sum(overridden.values()), len(crit)),
        "overrides_logged": actions.get("score_overridden", 0),
        "absence_confirmations_logged": actions.get("absence_confirmed", 0),
        "most_overridden": dict(overridden.most_common(5)),
    }


# --- report ------------------------------------------------------------------------------
def run(source: str = "reference") -> dict:
    model = load_scoring_model(config.SCORING_MODEL_PATH)
    rubric = {"criteria": flatten_criteria(model)}
    report = {"source": source, "model_version": model["version"], "cv": cv_section(),
              "llm_rejections": llm_rejections(), "interview": interview_section(rubric),
              "scores": score_section(model)}
    if source == "db":
        report["reviewer_activity"] = db_section()
    return report


def _src_name(src: str) -> str:
    return "Text transcript (exact text)" if src == "text_transcript" else "Recording → " + src.removeprefix("recording_")


def _pci(v, ci) -> str:
    """'94.4% [84.9–98.1%]': value with its 95% interval."""
    return _pct(v) if ci is None else f"{_pct(v)} [{fmt_ci(ci)}]"


def _pct(v) -> str:
    return "–" if v is None else f"{v:.1%}"


def to_markdown(r: dict) -> str:
    L = [f"# Evidence linking, explainability and reliability ({r['source']})", "",
         f"Generated by `python -m evaluation.explainability_report` with scoring model {r['model_version']}. "
         "Covers project_guide.md 7.2 item 4 (explainability, target 100 %) and item 6 (reliability and safety). "
         "Values in brackets are 95% intervals: Wilson for counts, recordings resampled for answer coverage, "
         "observations resampled for quote fidelity (`evaluation/stats.py`).", "",
         "## 1. Explainability: is every output linked to its source?", "",
         "### CV: extracted items and warnings", "",
         "| Dataset | Extractor | CVs | Quotes found at their exact position | Claim warnings with evidence | Gap notes (nothing to quote) |",
         "|---|---|---|---|---|---|"]
    for ds, by_ex in r["cv"].items():
        for ex, m in by_ex.items():
            L.append(f"| {ds} | `{ex}` | {m['cvs']} | {m['source_refs_grounded']}/{m['source_refs']} "
                     f"({_pci(m['grounded_share'], m['intervals']['grounded_share'])}) | {m['claim_warnings_with_evidence']}/{m['claim_warnings']} "
                     f"({_pci(m['claim_warning_evidence_share'], m['intervals']['claim_warning_evidence_share'])}) | "
                     f"{', '.join(f'{k} {v}' for k, v in m['gap_notes'].items()) or '–'} |")
    L += ["", "LLM quotes dropped by the grounding guard because they were not found in the CV text "
          "(they never reach the reviewer): "
          + "; ".join(f"{ds}: {v['rejected_quotes']} in {v['cvs']} CVs"
                      + (f" ({', '.join(f'{k} {n}' for k, n in v['by_section'].items())})" if v["by_section"] else "")
                      for ds, v in r["llm_rejections"].items()) + ".", "",
          "### Interview: observations", "",
          "| Source | Answers shown as an observation (≥ half) | Observations | Quote verbatim at its timestamp | Click lands on the quoted turn (±1 s) "
          "| Quote matches what was said | Mostly interviewer speech | Overlaps interviewer speech > 1 s (flagged) |",
          "|---|---|---|---|---|---|---|---|"]
    for src, m in r["interview"].items():
        L.append(f"| {_src_name(src)} | "
                 f"{m['answers_covered']}/{m['answers']} ({_pci(m['answers_covered_share'], m['intervals']['answers_covered_share'])}) | {m['observations']} | "
                 f"{m['linked']}/{m['observations']} ({_pci(m['linked_share'], m['intervals']['linked_share'])}) | {_pci(m['seek_ok_share'], m['intervals']['seek_ok_share'])} | "
                 f"{_pci(m['quote_fidelity_mean'], m['intervals']['quote_fidelity_mean'])} | {m['from_interviewer_speech']} | {m['with_interviewer_words']} ({m['with_interviewer_words_flagged']}) |")
    missed = [(src, a) for src, m in r["interview"].items() for a in m["answers_missed"]]
    if missed:
        L += ["", "Answers of which less than half reached the reviewer as an observation. The rest was labelled as "
              "interviewer speech by the speaker heuristic (e.g. Whisper wrote `O log n` as `O log ne olabilir?`, "
              "which looks like a question). It is still in the full transcript:", ""]
        L += [f"- {a['candidate']} {a['question_id']} at {a['start_sec']:.0f}s ({_src_name(src)}): "
              f"\"{a['text']}…\" (mislabelled part flagged for speaker review: "
              f"{'yes' if a['flagged_in_transcript'] else 'no'})" for src, a in missed]
    L += ["", "### Scores", "",
          "| Reference profiles | Candidates | Final scores | Criterion rows fully explained | Row status |",
          "|---|---|---|---|---|"]
    labels = {"A": "A: missing sections left not verified", "B": "B: missing sections confirmed absent by the reviewer"}
    for t, m in r["scores"].items():
        L.append(f"| {labels[t]} | {m['candidates']} | {m['final_scores']} | {m['explained_rows']}/{m['criterion_rows']} "
                 f"({_pci(m['explained_share'], m['explained_ci'])}) | {', '.join(f'{k} {v}' for k, v in m['statuses'].items())} |")
    L += ["", "A row is fully explained when it shows its weight and model version and either a rating with its "
          "contribution or an explicit `not_verified` status (never a silent zero).", "",
          "## 2. Reliability: how often does the system say \"not sure\"?", "",
          "### CV: not verified and warnings (default extractor `rule_based_v2`)", "",
          "| Dataset | Sections not verified (share of CVs) | Project fields not verified (share of projects) | Warnings |",
          "|---|---|---|---|"]
    for ds, by_ex in r["cv"].items():
        m = by_ex["rule_based_v2"]
        L.append(f"| {ds} | {', '.join(f'{k} {_pct(v)}' for k, v in m['sections_not_verified_share'].items())} | "
                 f"{', '.join(f'{k} {_pct(v)}' for k, v in m['project_fields_not_verified_share'].items())} | "
                 f"{', '.join(f'{k} {v}' for k, v in m['warnings_by_code'].items())} |")
    L += ["", "### Interview: uncertainty flags", "",
          "| Source | Segments | Low ASR confidence | Speaker to confirm | Observations flagged | No rubric keyword | Most frequent reasons |",
          "|---|---|---|---|---|---|---|"]
    for src, m in r["interview"].items():
        top = ", ".join(f"{k} {v}" for k, v in list(m["observation_reasons"].items())[:4])
        L.append(f"| {_src_name(src)} | {m['segments']} | "
                 f"{m['segments_low_asr_confidence']} | {m['segments_speaker_review']} | {_pct(m['uncertain_share'])} | "
                 f"{m['no_keyword_match']} | {top} |")
    L += ["", "### Reviewer overrides", ""]
    if "reviewer_activity" in r:
        a = r["reviewer_activity"]
        L += ["| Evaluations | Final scores | Criterion scores | Not verified | Overridden criteria (rate) | "
              "Overrides logged | Absence confirmations | Most overridden |", "|---|---|---|---|---|---|---|---|",
              f"| {a['evaluations']} | {a['final_scores']} | {a['criterion_scores']} | {_pct(a['not_verified_share'])} | "
              f"{a['criteria_with_override']} ({_pct(a['override_rate'])}) | {a['overrides_logged']} | "
              f"{a['absence_confirmations_logged']} | "
              f"{', '.join(f'{k} {v}' for k, v in a['most_overridden'].items()) or '–'} |"]
    else:
        L.append("Override rates need reviewer data: run `python -m evaluation.explainability_report --source db` "
                 "after the team trial.")
    L += ["", "## Reading the results", "",
          "- CV gap notes (`not_verified`, `needs_clarification`) name the missing field (e.g. `projects[*].tech_stack`) "
          "instead of quoting text, because the text does not exist. Per-project status is shown next to each project.",
          "- IE dataset v1 CVs have no certificates sections (the dataset predates that criterion), so certificates "
          "are not verified in every v1 CV.",
          "- Interview quotes are whole speaker turns. The text-transcript path has exact text, so it measures the "
          "linking logic alone; the recording path adds Whisper errors and heuristic speaker turns. The speaker columns compare the quote's time span with "
          "the true turns: \"mostly interviewer speech\" means more than half of the span is the interviewer, "
          "the last column counts quotes with more than 1 s of interviewer speech merged in (in brackets: how many "
          "of those carry a speaker-review flag).",
          "- \"Observations flagged\" is high by design: short answers, single keyword matches and hedged language are "
          "flagged so the reviewer checks them. Flags never change a score.", ""]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", choices=["reference", "db"], default="reference")
    args = ap.parse_args()
    report = run(args.source)
    OUT.mkdir(parents=True, exist_ok=True)
    stem = f"explainability_reliability_{args.source}"
    (OUT / f"{stem}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / f"{stem}.md").write_text(to_markdown(report), encoding="utf-8")
    print((OUT / f"{stem}.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()

"""Reviewer study analysis: R9 (review time) and R10 (inter-rater agreement), plus SUS and NASA-TLX.

Usage (from /backend), after the study:
    python -m evaluation.trial_analysis                                  # sessions from the database
    python -m evaluation.trial_analysis --questionnaire answers.csv      # + SUS / NASA-TLX
    python -m evaluation.trial_analysis --interruptions breaks.csv       # subtract noted interruptions

Measures (definitions as in the Assignment 2 report):
- R9 time reduction (%) = 100 x (mean unassisted time - mean assisted time) / mean unassisted time,
  from each participant's mean minutes per candidate in each condition; target >= 30%.
  Interval: participants resampled (paired bootstrap).
- R10 agreement: every pair of participants who rated the same candidate in the same condition is
  compared criterion by criterion on the rubric band (0-20, 21-50, 51-80, 81-100; a confirmed
  absence counts as 0-20, an unrated criterion as "not verified"). Reported: Cohen's kappa per
  participant pair, a pooled kappa over all pair-items (symmetric marginals), linearly weighted
  kappa on the ordinal bands, exact and within-one-band agreement. Target: kappa >= 0.61.
  Interval: candidates resampled.
- SUS (0-100, Brooke 1996) and raw NASA-TLX (mean of six 0-100 scales) from an optional CSV with
  columns participant, condition, sus1..sus10 (1-5), tlx_mental, tlx_physical, tlx_temporal,
  tlx_performance, tlx_effort, tlx_frustration (0-100). Empty cells are skipped.
"""
import argparse
import csv
import itertools
import json
import random
import statistics
from collections import defaultdict
from pathlib import Path

from .stats import REPS, SEED, _percentile, fmt_ci

OUT = Path(__file__).resolve().parent / "reports"
BANDS = ("0-20", "21-50", "51-80", "81-100")
NV = "not_verified"
TLX = ("tlx_mental", "tlx_physical", "tlx_temporal", "tlx_performance", "tlx_effort", "tlx_frustration")
R9_TARGET, R10_TARGET = 30.0, 0.61


def band(value) -> str:
    if value is None:
        return NV
    if value == "confirmed_absent":
        return BANDS[0]
    v = float(value)
    return BANDS[0] if v <= 20 else BANDS[1] if v <= 50 else BANDS[2] if v <= 80 else BANDS[3]


# --- agreement -------------------------------------------------------------------------------
def cohen_kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Cohen's kappa for (rater A label, rater B label) pairs; None when undefined."""
    n = len(pairs)
    if n == 0:
        return None
    labels = {x for p in pairs for x in p}
    po = sum(a == b for a, b in pairs) / n
    pe = sum((sum(a == k for a, _ in pairs) / n) * (sum(b == k for _, b in pairs) / n) for k in labels)
    return None if pe >= 1 else (po - pe) / (1 - pe)


def pooled_kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Kappa with symmetric marginals: rater order inside a pair carries no meaning."""
    return cohen_kappa(pairs + [(b, a) for a, b in pairs])


def weighted_kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Linearly weighted kappa on ordinal bands (pairs involving 'not verified' left out)."""
    pairs = [(BANDS.index(a), BANDS.index(b)) for a, b in pairs if a in BANDS and b in BANDS]
    pairs += [(b, a) for a, b in pairs]
    n, k = len(pairs), len(BANDS) - 1
    if n == 0:
        return None
    w = lambda i, j: 1 - abs(i - j) / k  # noqa: E731
    po = sum(w(a, b) for a, b in pairs) / n
    pa = [sum(a == i for a, _ in pairs) / n for i in range(len(BANDS))]
    pb = [sum(b == j for _, b in pairs) / n for j in range(len(BANDS))]
    pe = sum(w(i, j) * pa[i] * pb[j] for i in range(len(BANDS)) for j in range(len(BANDS)))
    return None if pe >= 1 else (po - pe) / (1 - pe)


def _bands(session: dict) -> dict[str, str]:
    return {f"{comp}.{crit}": band(v) for comp, crits in (session["ratings"] or {}).items() for crit, v in crits.items()}


def agreement(sessions: list[dict], condition: str) -> dict:
    done = [s for s in sessions if s["condition"] == condition and s["ratings"]]
    by_candidate = defaultdict(list)
    for s in done:
        by_candidate[s["candidate"]].append(s)
    items_by_candidate = {}
    pair_items = defaultdict(list)
    for cand, rows in by_candidate.items():
        items = []
        for a, b in itertools.combinations(sorted(rows, key=lambda r: r["participant"]), 2):
            ba, bb = _bands(a), _bands(b)
            for crit in sorted(set(ba) & set(bb)):
                items.append((ba[crit], bb[crit]))
                pair_items[(a["participant"], b["participant"])].append((ba[crit], bb[crit]))
        items_by_candidate[cand] = items
    all_items = [x for items in items_by_candidate.values() for x in items]

    def ci(fn):
        cands = [c for c, items in items_by_candidate.items() if items]
        if len(cands) < 2:
            return None
        rng, vals = random.Random(SEED), []
        for _ in range(REPS):
            sample = [x for c in (cands[rng.randrange(len(cands))] for _ in cands) for x in items_by_candidate[c]]
            v = fn(sample)
            if v is not None:
                vals.append(v)
        if not vals:
            return None
        vals.sort()
        return round(_percentile(vals, 0.025), 4), round(_percentile(vals, 0.975), 4)

    exact = sum(a == b for a, b in all_items)
    within = sum(a in BANDS and b in BANDS and abs(BANDS.index(a) - BANDS.index(b)) <= 1 for a, b in all_items)
    kappa = pooled_kappa(all_items)
    return {
        "condition": condition, "candidates": len(by_candidate), "sessions": len(done), "pair_items": len(all_items),
        "kappa": None if kappa is None else round(kappa, 4), "kappa_ci": ci(pooled_kappa),
        "weighted_kappa": None if (wk := weighted_kappa(all_items)) is None else round(wk, 4),
        "weighted_kappa_ci": ci(weighted_kappa),
        "exact_agreement": round(exact / len(all_items), 4) if all_items else None,
        "within_one_band": round(within / len(all_items), 4) if all_items else None,
        "per_pair": [{"pair": f"{a} / {b}", "items": len(v),
                      "kappa": None if (kp := cohen_kappa(v)) is None else round(kp, 4)}
                     for (a, b), v in sorted(pair_items.items())],
        "meets_r10": kappa is not None and kappa >= R10_TARGET,
    }


# --- review time -----------------------------------------------------------------------------
def review_time(sessions: list[dict]) -> dict:
    per = defaultdict(lambda: defaultdict(list))
    for s in sessions:
        if s["duration_sec"] is not None:
            per[s["participant"]][s["condition"]].append(s["duration_sec"] / 60)
    paired = {p: (statistics.mean(c["unassisted"]), statistics.mean(c["assisted"]))
              for p, c in per.items() if c["unassisted"] and c["assisted"]}

    def reduction(rows):
        manual = statistics.mean(r[0] for r in rows)
        return None if manual == 0 else 100 * (manual - statistics.mean(r[1] for r in rows)) / manual

    rows = list(paired.values())
    red = reduction(rows) if rows else None
    interval = None
    if len(rows) >= 2:
        rng, vals = random.Random(SEED), []
        for _ in range(REPS):
            v = reduction([rows[rng.randrange(len(rows))] for _ in rows])
            if v is not None:
                vals.append(v)
        vals.sort()
        interval = (round(_percentile(vals, 0.025), 2), round(_percentile(vals, 0.975), 2))
    return {
        "participants_with_both": len(rows),
        "mean_minutes_unassisted": round(statistics.mean(r[0] for r in rows), 2) if rows else None,
        "mean_minutes_assisted": round(statistics.mean(r[1] for r in rows), 2) if rows else None,
        "reduction_pct": None if red is None else round(red, 2), "reduction_pct_ci": interval,
        "per_participant": {p: {"unassisted_min": round(u, 2), "assisted_min": round(a, 2)} for p, (u, a) in paired.items()},
        "meets_r9": red is not None and red >= R9_TARGET,
    }


# --- questionnaires --------------------------------------------------------------------------
def sus_score(row: dict) -> float | None:
    try:
        vals = [int(row[f"sus{i}"]) for i in range(1, 11)]
    except (KeyError, TypeError, ValueError):
        return None
    return 2.5 * sum((v - 1) if i % 2 == 0 else (5 - v) for i, v in enumerate(vals))


def tlx_score(row: dict) -> float | None:
    try:
        vals = [float(row[k]) for k in TLX]
    except (KeyError, TypeError, ValueError):
        return None
    return statistics.mean(vals)


def questionnaire(path: Path) -> dict:
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    out = {}
    for name, fn in (("sus", sus_score), ("nasa_tlx", tlx_score)):
        for cond in sorted({r.get("condition", "") for r in rows}):
            vals = [v for r in rows if r.get("condition", "") == cond and (v := fn(r)) is not None]
            if vals:
                out[f"{name}_{cond or 'all'}"] = {"n": len(vals), "mean": round(statistics.mean(vals), 1),
                                                  "sd": round(statistics.stdev(vals), 1) if len(vals) > 1 else None}
    return out


# --- data ------------------------------------------------------------------------------------
def load_sessions() -> list[dict]:
    from sqlalchemy import select

    from app.database import SessionLocal
    from app.models import TrialSession
    with SessionLocal() as db:
        return [{"participant": s.participant.username, "candidate": s.candidate.anonymized_code,
                 "condition": s.condition, "position": s.position, "duration_sec": s.duration_sec,
                 "ratings": s.ratings} for s in db.scalars(select(TrialSession)) if s.submitted_at]


def apply_interruptions(sessions: list[dict], path: Path) -> list[dict]:
    """Subtract facilitator-noted interruptions (CSV: participant, candidate, minutes) from review time."""
    breaks = defaultdict(float)
    for row in csv.DictReader(path.open(encoding="utf-8")):
        breaks[(row["participant"].strip(), row["candidate"].strip())] += float(row["minutes"])
    out = []
    for s in sessions:
        b = breaks.get((s["participant"], s["candidate"]), 0.0)
        if b and s["duration_sec"] is not None:
            s = {**s, "duration_sec": max(0.0, s["duration_sec"] - 60 * b), "interruption_min": b}
        out.append(s)
    return out


def run(sessions: list[dict], questionnaire_path: Path | None = None) -> dict:
    adjusted = [{"participant": s["participant"], "candidate": s["candidate"], "minutes": s["interruption_min"]}
                for s in sessions if s.get("interruption_min")]
    return {"sessions": len(sessions), "interruptions_subtracted": adjusted, "participants": len({s["participant"] for s in sessions}),
            "time": review_time(sessions),
            "agreement": {c: agreement(sessions, c) for c in ("assisted", "unassisted")},
            "questionnaire": questionnaire(questionnaire_path) if questionnaire_path else None}


def _v(x, unit="") -> str:
    return "–" if x is None else f"{x}{unit}"


def to_markdown(r: dict) -> str:
    t = r["time"]
    L = ["# Reviewer study results", "",
         f"Generated by `python -m evaluation.trial_analysis` from {r['sessions']} submitted sessions of "
         f"{r['participants']} participants. Intervals are 95% bootstrap intervals.", "",
         "## R9: review time", "",
         "| Measure | Value |", "|---|---|",
         f"| Participants with both conditions | {t['participants_with_both']} |",
         f"| Mean minutes per candidate, unassisted | {_v(t['mean_minutes_unassisted'])} |",
         f"| Mean minutes per candidate, assisted | {_v(t['mean_minutes_assisted'])} |",
         f"| Time reduction | {_v(t['reduction_pct'], '%')} "
         f"[{fmt_ci(t['reduction_pct_ci'] and tuple(x / 100 for x in t['reduction_pct_ci']))}] |",
         f"| R9 target (>= {R9_TARGET:.0f}%) met | {'–' if t['reduction_pct'] is None else 'yes' if t['meets_r9'] else 'no'} |", "",
         *([f"Interruptions subtracted: " + "; ".join(f"{a['participant']} {a['candidate']} {a['minutes']} min"
                                                     for a in r["interruptions_subtracted"]) + ".", ""]
           if r.get("interruptions_subtracted") else []),
         "## R10: agreement between reviewers (rubric bands)", "",
         "| Condition | Candidates | Pair-items | Kappa | Weighted kappa | Exact | Within one band | R10 (>= 0.61) |",
         "|---|---|---|---|---|---|---|---|"]
    for cond, a in r["agreement"].items():
        L.append(f"| {cond} | {a['candidates']} | {a['pair_items']} | {_v(a['kappa'])} "
                 f"[{fmt_ci(a['kappa_ci'], pct=False)}] | {_v(a['weighted_kappa'])} "
                 f"[{fmt_ci(a['weighted_kappa_ci'], pct=False)}] | {_v(a['exact_agreement'])} | "
                 f"{_v(a['within_one_band'])} | {'–' if a['kappa'] is None else 'yes' if a['meets_r10'] else 'no'} |")
    L += ["", "Per participant pair:", "", "| Condition | Pair | Items | Kappa |", "|---|---|---|---|"]
    L += [f"| {cond} | {p['pair']} | {p['items']} | {_v(p['kappa'])} |"
          for cond, a in r["agreement"].items() for p in a["per_pair"]]
    if r["questionnaire"]:
        L += ["", "## Questionnaires", "", "| Scale | n | Mean | SD |", "|---|---|---|---|"]
        L += [f"| {k} | {v['n']} | {v['mean']} | {_v(v['sd'])} |" for k, v in r["questionnaire"].items()]
    L += ["", "Small exploratory sample on synthetic candidates; report individual values and do not generalise to "
          "professional recruiters.", ""]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--questionnaire", type=Path, help="CSV with SUS / NASA-TLX answers")
    ap.add_argument("--interruptions", type=Path, help="CSV participant,candidate,minutes noted by the facilitator")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    sessions = load_sessions()
    if args.interruptions:
        sessions = apply_interruptions(sessions, args.interruptions)
    report = run(sessions, args.questionnaire)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "trial_results.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (args.out / "trial_results.md").write_text(to_markdown(report), encoding="utf-8")
    print(to_markdown(report))


if __name__ == "__main__":
    main()

"""One-at-a-time (OAT) weight sensitivity analysis (project_guide.md 3.4, 7.2 item 5).

Every weight of the active scoring model (component weights W_k and criterion weights w_kj) is
perturbed by -20 %, -10 %, +10 % and +20 % (relative). The other weights of the same group are
rescaled proportionally so the group still sums to 1. For each perturbation the candidates are
re-scored with the deterministic engine and compared with the baseline:

- Spearman rho and Kendall tau between baseline and perturbed scores (1.0 = same order)
- order flips: candidate pairs whose order is strictly reversed (ties broken by the change are
  not flips), the largest rank shift and the largest score change

Usage (from /backend):
    python -m evaluation.sensitivity_oat                    # reference profiles (IE dataset v2)
    python -m evaluation.sensitivity_oat --source db        # reviewer-confirmed scores in the database

Reference profiles are PROVISIONAL inputs until reviewer scores exist (team trial):
- CV criteria: midpoint of the draft answer-key band (0-20 -> 10, 21-50 -> 35.5, 51-80 -> 65.5,
  81-100 -> 90.5); answer keys are drafts pending IE review.
- Interview criteria: midpoint of the IE target range for all four dimensions (the IE answer key
  gives totals only), so interview criterion weights cannot change the order in this data.
- Criteria the answer key marks not_verified (missing experience/certificates sections) are
  treated two ways: A = no reviewer confirmation (candidate has no final score and is left out),
  B = the reviewer confirms the section is absent from the CV (absence rule): the engine rates the
  criterion with the rubric's absent_score. Only criteria with an absence_policy can be confirmed;
  any other not_verified criterion stays not_verified.
"""
import argparse
import json
from datetime import date
from pathlib import Path

from app import config
from app.modules.scoring_engine import CONFIRMED_ABSENT, flatten_criteria, load_scoring_model, score_model

ROOT = Path(__file__).resolve().parents[2]
V2 = ROOT / "sample_data" / "ie_dataset_v2"
OUT = Path(__file__).resolve().parent / "reports"
DELTAS = (-0.20, -0.10, 0.10, 0.20)
BAND_MID = {"0-20": 10.0, "21-50": 35.5, "51-80": 65.5, "81-100": 90.5}


# --- statistics (no external dependency) ----------------------------------------------
def _ranks(values: list[float]) -> list[float]:
    """Average ranks, 1 = highest value."""
    order = sorted(range(len(values)), key=lambda i: -values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(a: list[float], b: list[float]) -> float:
    n = len(a)
    if n < 2:
        return 1.0
    ra, rb = _ranks(a), _ranks(b)
    ma, mb = sum(ra) / n, sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra) ** 0.5
    vb = sum((y - mb) ** 2 for y in rb) ** 0.5
    return 1.0 if va == 0 or vb == 0 else cov / (va * vb)


def kendall_tau_b(a: list[float], b: list[float]) -> float:
    conc = disc = ties_a = ties_b = 0
    n = len(a)
    for i in range(n):
        for j in range(i + 1, n):
            da, db = a[i] - a[j], b[i] - b[j]
            if da == 0 and db == 0:
                continue
            if da == 0:
                ties_a += 1
            elif db == 0:
                ties_b += 1
            elif (da > 0) == (db > 0):
                conc += 1
            else:
                disc += 1
    denom = ((conc + disc + ties_a) * (conc + disc + ties_b)) ** 0.5
    return 1.0 if denom == 0 else (conc - disc) / denom


# --- perturbation -----------------------------------------------------------------------
def perturb(group: dict[str, float], key: str, delta: float) -> dict[str, float]:
    """Change one weight by `delta` (relative) and rescale the others to keep the sum at 1."""
    new = group[key] * (1 + delta)
    rest = sum(v for k, v in group.items() if k != key)
    scale = (1 - new) / rest if rest else 0
    return {k: (new if k == key else v * scale) for k, v in group.items()}


def baseline_weights(model: dict) -> tuple[dict, dict]:
    comp = {c["id"]: c["weight"] for c in model["components"]}
    crit = {c["id"]: {k["id"]: k["weight"] for k in c["criteria"]} for c in model["components"]}
    return comp, crit


def score_all(model, profiles, comp_w, crit_w, use_final: bool) -> dict[str, float]:
    out = {}
    for pid, ratings in profiles.items():
        r = score_model(model, ratings, weights=crit_w, component_weights=comp_w)
        if use_final:
            if r["total_indicative_score"] is not None:
                out[pid] = r["total_indicative_score"]
        else:
            cv = next(c for c in r["components"] if c["component_id"] == "cv")
            if cv["status"] == "complete":
                out[pid] = cv["score"]
    return out


def order_flips(a: list[float], b: list[float]) -> int:
    return sum(1 for i in range(len(a)) for j in range(i + 1, len(a))
               if (a[i] - a[j]) * (b[i] - b[j]) < 0)


def ties(scores: dict) -> list[list[str]]:
    groups: dict = {}
    for k, v in scores.items():
        groups.setdefault(round(v, 6), []).append(k)
    return [sorted(g) for g in groups.values() if len(g) > 1]


def compare(base: dict, new: dict) -> dict:
    ids = sorted(base)
    a, b = [base[i] for i in ids], [new[i] for i in ids]
    ra, rb = _ranks(a), _ranks(b)
    shifts = [abs(x - y) for x, y in zip(ra, rb)]
    return {"spearman": round(spearman(a, b), 4), "kendall_tau": round(kendall_tau_b(a, b), 4),
            "order_flips": order_flips(a, b), "max_rank_shift": max(shifts, default=0),
            "max_score_change": round(max((abs(x - y) for x, y in zip(a, b)), default=0), 2)}


def run(model, profiles, use_final: bool, components: list[str]) -> dict:
    comp_w, crit_w = baseline_weights(model)
    base = score_all(model, profiles, comp_w, crit_w, use_final)
    rows = []
    targets = ([("component", None, k) for k in comp_w] if use_final else []) + \
        [("criterion", cid, k) for cid in components for k in crit_w[cid]]
    for level, cid, key in targets:
        for d in DELTAS:
            if level == "component":
                cw, kw = perturb(comp_w, key, d), crit_w
            else:
                cw, kw = comp_w, {**crit_w, cid: perturb(crit_w[cid], key, d)}
            new = score_all(model, profiles, cw, kw, use_final)
            rows.append({"level": level, "component": cid, "weight": key, "delta": d, **compare(base, new)})
    return {"candidates": len(base), "baseline": dict(sorted(base.items(), key=lambda kv: -kv[1])),
            "baseline_ties": ties(base), "rows": rows}


# --- data sources -------------------------------------------------------------------------
def reference_profiles(model, treatment: str) -> tuple[dict, dict]:
    """treatment "A": not_verified stays None; "B": reviewer confirms absence where the rubric allows it."""
    absence_allowed = {c["id"] for c in flatten_criteria(model) if c.get("absence_policy")}
    iv_ids = [k["id"] for k in next(c for c in model["components"] if c["id"] == "interview")["criteria"]]
    full, cv_only = {}, {}
    for path in sorted((V2 / "answer_keys").glob("CV-*.json")):
        key = json.loads(path.read_text(encoding="utf-8"))
        cv = {c: (BAND_MID[b] if b in BAND_MID
                  else CONFIRMED_ABSENT if treatment == "B" and c in absence_allowed else None)
              for c, b in key["expected_bands"].items()}
        cv_only[key["candidate"]] = {"cv": cv}
        if key["interview"]:
            lo, hi = key["interview"]["target_range"]
            full[key["candidate"]] = {"cv": cv, "interview": {c: (lo + hi) / 2 for c in iv_ids}}
    return full, cv_only


def db_profiles(model) -> tuple[dict, dict]:
    from sqlalchemy import select

    from app.database import SessionLocal
    from app.models import EvaluationScore, RubricConfig
    full, cv_only = {}, {}
    with SessionLocal() as db:
        active = db.scalar(select(RubricConfig).where(RubricConfig.is_active.is_(True)))
        for ev in db.scalars(select(EvaluationScore).where(EvaluationScore.rubric_id == active.id)):
            status = {c["component_id"]: c["status"] for c in ev.component_scores}
            ratings: dict = {}
            for c in ev.criterion_scores:
                if status.get(c["component_id"]) != "missing":
                    value = CONFIRMED_ABSENT if c.get("status") == "confirmed_absent" else c["human_final_score"]
                    ratings.setdefault(c["component_id"], {})[c["criterion_id"]] = value
            code = ev.candidate.anonymized_code
            cv_only[code] = {"cv": ratings.get("cv", {})} if "cv" in ratings else None
            full[code] = ratings
    return full, {k: v for k, v in cv_only.items() if v}


# --- report -------------------------------------------------------------------------------
def summarise(result: dict) -> dict:
    rows = result["rows"]
    if not rows:
        return {}
    by10 = [r for r in rows if abs(r["delta"]) == 0.10]
    by20 = [r for r in rows if abs(r["delta"]) == 0.20]
    worst = max(rows, key=lambda r: (r["order_flips"], r["max_score_change"]))
    return {"min_kendall_10": min(r["kendall_tau"] for r in by10), "min_kendall_20": min(r["kendall_tau"] for r in by20),
            "min_spearman_10": min(r["spearman"] for r in by10), "min_spearman_20": min(r["spearman"] for r in by20),
            "max_rank_shift_10": max(r["max_rank_shift"] for r in by10), "max_rank_shift_20": max(r["max_rank_shift"] for r in by20),
            "max_score_change_20": max(r["max_score_change"] for r in by20),
            "max_order_flips_10": max(r["order_flips"] for r in by10), "max_order_flips_20": max(r["order_flips"] for r in by20),
            "most_sensitive": f"{worst['component'] + '.' if worst['component'] else ''}{worst['weight']} {worst['delta']:+.0%}"}


def to_markdown(report: dict) -> str:
    lines = [f"# OAT weight sensitivity ({report['source']})", "",
             f"Generated by `python -m evaluation.sensitivity_oat{'' if report['source'] == 'reference' else ' --source db'}` "
             f"on {report['date']} with scoring model {report['model_version']}.", ""]
    if report["source"] == "reference":
        lines += ["**Provisional:** reference profiles from the draft answer keys and IE interview targets "
                  "(see the module docstring). Re-run with `--source db` after the reviewer trial.", ""]
    for name, res in report["analyses"].items():
        s = res["summary"]
        lines += [f"## {res['title']}", "", res["note"], "", f"Candidates: {res['candidates']}", ""]
        if not s:
            lines += ["Not enough candidates.", ""]
            continue
        lines += ["| | ±10 % | ±20 % |", "|---|---|---|",
                  f"| Lowest Kendall τ | {s['min_kendall_10']} | {s['min_kendall_20']} |",
                  f"| Lowest Spearman ρ | {s['min_spearman_10']} | {s['min_spearman_20']} |",
                  f"| Most order flips (pairs reversed) | {s['max_order_flips_10']} | {s['max_order_flips_20']} |",
                  f"| Largest rank shift | {s['max_rank_shift_10']:g} | {s['max_rank_shift_20']:g} |",
                  "", (f"Baseline ties (any change splits them; a 0.5 rank shift is a split tie, not a flip): "
                       f"{'; '.join(' = '.join(g) for g in res['baseline_ties'])}." if res["baseline_ties"] else "No baseline ties."),
                  "", f"Largest score change at ±20 %: {s['max_score_change_20']} points. "
                  f"Most sensitive perturbation: `{s['most_sensitive']}`.", "",
                  "| Weight | Δ | Kendall τ | Spearman ρ | Order flips | Max shift | Max score change |",
                  "|---|---|---|---|---|---|---|"]
        for r in res["rows"]:
            name_w = f"{r['component'] + '.' if r['component'] else ''}{r['weight']}"
            lines.append(f"| {name_w} | {r['delta']:+.0%} | {r['kendall_tau']} | {r['spearman']} | {r['order_flips']} | "
                         f"{r['max_rank_shift']:g} | {r['max_score_change']} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", choices=["reference", "db"], default="reference")
    args = ap.parse_args()
    model = load_scoring_model(config.SCORING_MODEL_PATH)
    analyses = {}
    if args.source == "reference":
        for treatment, label in (("A", "no reviewer confirmation: candidates with not-verified criteria have no final score"),
                                 ("B", "reviewer confirms missing experience/certificates sections as absent (absence rule, "
                                       "rubric absent_score)")):
            full, cv_only = reference_profiles(model, treatment)
            for scope, profiles, final, comps in (("final", full, True, ["cv", "interview"]), ("cv", cv_only, False, ["cv"])):
                res = run(model, profiles, final, comps)
                res["summary"] = summarise(res)
                res["title"] = (f"{'Final score, 12 interviewed candidates' if scope == 'final' else 'CV score, 40 CVs'}"
                                f" · treatment {treatment}")
                res["note"] = f"Treatment {treatment}: {label}."
                analyses[f"{scope}_{treatment}"] = res
    else:
        full, cv_only = db_profiles(model)
        for scope, profiles, final, comps in (("final", full, True, ["cv", "interview"]), ("cv", cv_only, False, ["cv"])):
            res = run(model, profiles, final, comps)
            res["summary"] = summarise(res)
            res["title"] = "Final score, reviewer-scored candidates" if final else "CV score, reviewer-scored candidates"
            res["note"] = "Reviewer-confirmed scores stored for the active model."
            analyses[scope] = res
    report = {"source": args.source, "date": str(date.today()), "model_version": model["version"], "analyses": analyses}
    OUT.mkdir(parents=True, exist_ok=True)
    stem = f"sensitivity_oat_{args.source}"
    (OUT / f"{stem}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / f"{stem}.md").write_text(to_markdown(report), encoding="utf-8")
    for name, res in analyses.items():
        print(name, res["candidates"], res["summary"])


if __name__ == "__main__":
    main()

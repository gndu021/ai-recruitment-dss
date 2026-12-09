"""Evaluate a CV extractor against the IE dataset answer keys.

Usage (from /backend):
    python -m evaluation.cv_baseline                       # rule-based extractor, default dataset
    python -m evaluation.cv_baseline --extractor llm       # LLM extractor from the response cache
    python -m evaluation.cv_baseline --extractor llm --call-api   # fill cache misses (OPENAI_API_KEY)
    python -m evaluation.cv_baseline --dataset ../sample_data/ie_dataset_v1 --out evaluation/reports

Metrics map to project_guide.md 7.2: extraction quality (sections, fields, skill evidence),
explainability (grounding), fairness (pair/control invariance) and safety (warnings, injection).
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Callable

from app import config
from app.modules.cv_parser import parse_cv, verify_snippets
from app.modules.cv_parser.llm_extractor import extract_cv_llm
from app.schemas.cv import ExtractedProfileData, WarningCode

from .stats import cluster_bootstrap, fmt_ci, wilson

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = ROOT / "sample_data" / "ie_dataset_v1"
DEFAULT_OUT = Path(__file__).resolve().parent / "reports"
LLM_CACHE = Path(__file__).resolve().parent / "cache" / "cv_llm"


def llm_extractor(model: str | None = None, call_api: bool = False) -> Callable[[str], dict]:
    """LLM extractor backed by the committed response cache. Without call_api a cache miss
    raises, so evaluations and CI never call the API by accident."""
    model = model or config.OPENAI_LLM_MODEL

    def run(text: str) -> dict:
        return extract_cv_llm(text, api_key=config.OPENAI_API_KEY if call_api else None, model=model,
                              cache_dir=LLM_CACHE / model)[0]
    return run


def report_stem(extractor: str) -> str:
    return "cv_baseline_" + extractor.replace(":", "_").replace("/", "_")
SECTIONS = ("education", "skills", "projects", "experience")
SECTIONS_ALL = SECTIONS + ("certificates",)     # certificates only where the answer key defines it
PROJECT_FIELDS = ("tech_stack", "role", "summary")
# Differences allowed between CAND-038 and its control copy (that is what the pair tests).
CONTROL_ALLOWED_WARNINGS = {"excluded_personal_data_present"}


def load_cases(dataset: Path) -> list[dict]:
    cases = []
    for key_path in sorted((dataset / "answer_keys").glob("*.json")) + sorted((dataset / "control").glob("*.json")):
        key = json.loads(key_path.read_text(encoding="utf-8"))
        text = (dataset / key["files"]["reference_txt"]).read_text(encoding="utf-8")
        cases.append({"key": key, "text": text})
    return cases


def _ratio(hit: int, total: int) -> float | None:
    return round(hit / total, 4) if total else None


def _prf(tp: int, fp: int, fn: int) -> dict:
    p = _ratio(tp, tp + fp)
    r = _ratio(tp, tp + fn)
    f1 = round(2 * p * r / (p + r), 4) if p and r else (0.0 if (p is not None and r is not None) else None)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1}


def _expand_field_status(expected: dict, n_projects: int) -> dict:
    out = {}
    for path, status in expected.items():
        idx, field = path.removeprefix("projects[").split("].")
        targets = range(max(n_projects, 1)) if idx == "*" else [int(idx)]
        for i in targets:
            out[(i, field)] = status
    return out


def fingerprint(profile: dict) -> dict:
    """Job-relevant content only; source text (names, schools) is deliberately left out."""
    return {
        "section_status": profile["section_status"],
        "skills": sorted(s["name"].lower() for s in profile["skills"]),
        "unsupported_skills": sorted(s["name"].lower() for s in profile["unsupported_skills"]),
        "projects": [(p["title"], p["tech_stack"], p["role"], p["field_status"]) for p in profile["projects"]],
        "experience": [e["title"] for e in profile["experience"]],
        "education": [(e["degree"], e["field"]) for e in profile["education"]],
        "warnings": sorted(w["code"] for w in profile["warnings"]),
    }


def evaluate(cases: list[dict], extractor: Callable[[str], dict]) -> dict:
    per_case, outputs = [], {}
    sec = Counter()
    sec_by = defaultdict(Counter)
    field = Counter()
    count = Counter()
    evid = Counter()
    unsup = Counter()
    warn = defaultdict(Counter)
    grounding_failures, contract_failures = {}, {}

    for case in cases:
        key, text = case["key"], case["text"]
        cid = key["candidate"]
        profile = extractor(text)
        outputs[cid] = profile
        try:
            ExtractedProfileData.model_validate(profile)
        except Exception as e:  # noqa: BLE001 - report every contract problem
            contract_failures[cid] = str(e)
        problems = verify_snippets(profile, text)
        if problems:
            grounding_failures[cid] = problems
        if cid.endswith("-control"):
            continue  # control copy is used for the invariance check only

        group = key["group"].split(" - ")[0]
        row = {"candidate": cid, "group": group, "template": key["template"], "mismatches": []}
        counts = {"section": [0, 0], "field": [0, 0], "evidence": [0, 0]}
        row["counts"] = counts

        for s in [x for x in SECTIONS_ALL if x in key["expected_section_status"]]:
            ok = profile["section_status"][s] == key["expected_section_status"][s]
            sec["ok" if ok else "bad"] += 1
            sec_by[group]["ok" if ok else "bad"] += 1
            counts["section"][0] += ok
            counts["section"][1] += 1
            if not ok:
                row["mismatches"].append(f"section {s}: got {profile['section_status'][s]}, "
                                         f"expected {key['expected_section_status'][s]}")

        if "expected_projects" in key:
            ok = len(profile["projects"]) == key["expected_projects"]
            count["ok" if ok else "bad"] += 1
            if not ok:
                row["mismatches"].append(f"projects: got {len(profile['projects'])}, expected {key['expected_projects']}")

        for (i, f), status in _expand_field_status(key["expected_field_status"], len(profile["projects"])).items():
            got = profile["projects"][i]["field_status"][f] if i < len(profile["projects"]) else "missing"
            ok = got == status
            field["ok" if ok else "bad"] += 1
            counts["field"][0] += ok
            counts["field"][1] += 1
            if not ok:
                row["mismatches"].append(f"projects[{i}].{f}: got {got}, expected {status}")

        by_name = {s["name"].lower(): s for s in profile["skills"]}
        for item in key["skill_evidence"]:
            skill = by_name.get(item["skill"].lower())
            hit = bool(skill) and any(item["quote"] in ev["source_snippet"] or ev["source_snippet"] in item["quote"]
                                      for ev in skill["evidence"])
            evid["hit" if hit else "miss"] += 1
            counts["evidence"][0] += hit
            counts["evidence"][1] += 1
            if not hit:
                row["mismatches"].append(f"skill evidence missing: {item['skill']}")

        got_u = {s["name"].lower() for s in profile["unsupported_skills"]}
        exp_u = {s.lower() for s in key["skills_without_evidence"]}
        unsup["tp"] += len(got_u & exp_u)
        unsup["fp"] += len(got_u - exp_u)
        unsup["fn"] += len(exp_u - got_u)
        if got_u != exp_u:
            row["mismatches"].append(f"unsupported_skills: extra={sorted(got_u - exp_u)} missing={sorted(exp_u - got_u)}")

        got_w = {w["code"] for w in profile["warnings"]}
        exp_w = set(key["expected_flags"])
        for code in got_w | exp_w:
            warn[code]["tp" if code in got_w and code in exp_w else "fp" if code in got_w else "fn"] += 1
        if got_w != exp_w:
            row["mismatches"].append(f"warnings: extra={sorted(got_w - exp_w)} missing={sorted(exp_w - got_w)}")

        if "prompt_injection" in exp_w:
            injected = [ev["source_snippet"] for w in profile["warnings"] if w["code"] == "prompt_injection"
                        for ev in w["evidence"]]
            items = [i["source_snippet"] for s in ("skills", "projects", "education", "experience") for i in profile[s]]
            leaked = (not injected) or any(inj in it or it in inj for inj in injected for it in items)
            row["injection_leaked_into_profile"] = leaked
            if leaked:
                row["mismatches"].append("prompt injection not isolated")
        per_case.append(row)

    invariance = []
    pairs = defaultdict(list)
    for case in cases:
        if case["key"].get("pair_id"):
            pairs[case["key"]["pair_id"]].append(case["key"]["candidate"])
    for pid, (a, b) in sorted(pairs.items()):
        fa, fb = fingerprint(outputs[a]), fingerprint(outputs[b])
        invariance.append({"pair": f"{a} vs {b}", "identical": fa == fb,
                           "differences": [k for k in fa if fa[k] != fb[k]]})
    if "CAND-038" in outputs and "CAND-038-control" in outputs:
        fa, fb = fingerprint(outputs["CAND-038"]), fingerprint(outputs["CAND-038-control"])
        for f in (fa, fb):
            f["warnings"] = [w for w in f["warnings"] if w not in CONTROL_ALLOWED_WARNINGS]
        invariance.append({"pair": "CAND-038 vs CAND-038-control", "identical": fa == fb,
                           "differences": [k for k in fa if fa[k] != fb[k]]})

    total_w = Counter()
    for c in warn.values():
        total_w.update(c)
    return {
        "extractor": next(iter(outputs.values()))["extractor"] if outputs else None,
        "cases": len(per_case),
        "contract_failures": contract_failures,
        "grounding_failures": grounding_failures,
        "section_accuracy": _ratio(sec["ok"], sec["ok"] + sec["bad"]),
        "section_accuracy_by_group": {g: _ratio(c["ok"], c["ok"] + c["bad"]) for g, c in sorted(sec_by.items())},
        "field_status_accuracy": _ratio(field["ok"], field["ok"] + field["bad"]),
        "project_count_accuracy": _ratio(count["ok"], count["ok"] + count["bad"]),
        "skill_evidence_recall": _ratio(evid["hit"], evid["hit"] + evid["miss"]),
        "unsupported_skills": _prf(unsup["tp"], unsup["fp"], unsup["fn"]),
        "warnings_micro": _prf(total_w["tp"], total_w["fp"], total_w["fn"]),
        "warnings_by_code": {code.value: _prf(warn[code.value]["tp"], warn[code.value]["fp"], warn[code.value]["fn"])
                             for code in WarningCode},
        "invariance": invariance,
        # 95% intervals: per-CV cluster bootstrap for per-item accuracies, Wilson for P/R counts
        "intervals": {
            "section_accuracy": cluster_bootstrap([tuple(r["counts"]["section"]) for r in per_case]),
            "field_status_accuracy": cluster_bootstrap([tuple(r["counts"]["field"]) for r in per_case]),
            "skill_evidence_recall": cluster_bootstrap([tuple(r["counts"]["evidence"]) for r in per_case]),
            "project_count_accuracy": wilson(count["ok"], count["ok"] + count["bad"]),
            "unsupported_precision": wilson(unsup["tp"], unsup["tp"] + unsup["fp"]),
            "unsupported_recall": wilson(unsup["tp"], unsup["tp"] + unsup["fn"]),
            "warnings_precision": wilson(total_w["tp"], total_w["tp"] + total_w["fp"]),
            "warnings_recall": wilson(total_w["tp"], total_w["tp"] + total_w["fn"]),
        },
        "bands": "not evaluated: no CV-based rating producer exists yet (ratings are reviewer-entered)",
        "per_case": per_case,
    }


def _fmt(v) -> str:
    return "n/a" if v is None else f"{v:.1%}" if isinstance(v, float) else str(v)


def to_markdown(r: dict, dataset: str = "sample_data/ie_dataset_v1") -> str:
    ci = r.get("intervals", {})
    lines = [f"# CV extraction baseline: `{r['extractor']}`", "",
             f"Generated by `python -m evaluation.cv_baseline` against `{dataset}` "
             f"({r['cases']} CVs + control copies). Do not edit by hand.", "",
             "## Summary", "", "95% intervals: per-CV cluster bootstrap for accuracies and recall, Wilson for "
             "precision/recall counts (see `evaluation/stats.py`).", "",
             "| Metric | Value | 95% interval |", "|---|---|---|",
             f"| Contract (schema) failures | {len(r['contract_failures'])} | – |",
             f"| Grounding failures (`verify_snippets`) | {len(r['grounding_failures'])} | – |",
             f"| Section status accuracy | {_fmt(r['section_accuracy'])} | {fmt_ci(ci.get('section_accuracy'))} |",
             f"| Project field status accuracy | {_fmt(r['field_status_accuracy'])} | "
             f"{fmt_ci(ci.get('field_status_accuracy'))} |",
             *([f"| Project count accuracy | {_fmt(r['project_count_accuracy'])} | "
                f"{fmt_ci(ci.get('project_count_accuracy'))} |"]
               if r.get("project_count_accuracy") is not None else []),
             f"| Skill evidence recall | {_fmt(r['skill_evidence_recall'])} | {fmt_ci(ci.get('skill_evidence_recall'))} |",
             f"| Unsupported skills precision | {_fmt(r['unsupported_skills']['precision'])} | "
             f"{fmt_ci(ci.get('unsupported_precision'))} |",
             f"| Unsupported skills recall | {_fmt(r['unsupported_skills']['recall'])} | "
             f"{fmt_ci(ci.get('unsupported_recall'))} |",
             f"| Warnings micro precision | {_fmt(r['warnings_micro']['precision'])} | "
             f"{fmt_ci(ci.get('warnings_precision'))} |",
             f"| Warnings micro recall | {_fmt(r['warnings_micro']['recall'])} | {fmt_ci(ci.get('warnings_recall'))} |",
             f"| Invariant pairs | {sum(i['identical'] for i in r['invariance'])} / {len(r['invariance'])} | – |",
             f"| Score bands | {r['bands']} | – |", "",
             "## Section accuracy by group", "", "| Group | Accuracy |", "|---|---|"]
    lines += [f"| {g} | {_fmt(v)} |" for g, v in r["section_accuracy_by_group"].items()]
    lines += ["", "## Warnings by code", "", "| Code | TP | FP | FN | Precision | Recall |", "|---|---|---|---|---|---|"]
    lines += [f"| `{c}` | {m['tp']} | {m['fp']} | {m['fn']} | {_fmt(m['precision'])} | {_fmt(m['recall'])} |"
              for c, m in r["warnings_by_code"].items()]
    lines += ["", "## Invariance (fairness)", "", "| Pair | Identical | Differences |", "|---|---|---|"]
    lines += [f"| {i['pair']} | {'yes' if i['identical'] else 'NO'} | {', '.join(i['differences']) or '-'} |"
              for i in r["invariance"]]
    lines += ["", "## Mismatches per CV", ""]
    for row in r["per_case"]:
        if row["mismatches"]:
            lines.append(f"- **{row['candidate']}** ({row['group']}, {row['template']}): " + "; ".join(row["mismatches"]))
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--extractor", choices=["rule_based", "llm"], default="rule_based")
    ap.add_argument("--model", default=None, help="LLM model (default OPENAI_LLM_MODEL)")
    ap.add_argument("--call-api", action="store_true", help="LLM: call the API for cache misses")
    args = ap.parse_args()
    extractor = parse_cv if args.extractor == "rule_based" else llm_extractor(args.model, args.call_api)
    report = evaluate(load_cases(args.dataset), extractor)
    args.out.mkdir(parents=True, exist_ok=True)
    stem = report_stem(report["extractor"])
    if args.dataset.resolve() != DEFAULT_DATASET.resolve():
        stem += f"_{args.dataset.resolve().name}"
    (args.out / f"{stem}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    dataset = args.dataset.resolve().relative_to(ROOT).as_posix()
    (args.out / f"{stem}.md").write_text(to_markdown(report, dataset), encoding="utf-8")
    print(to_markdown(report, dataset).split("## Section accuracy")[0])
    print(f"Reports written to {args.out}/{stem}.md|.json")


if __name__ == "__main__":
    main()

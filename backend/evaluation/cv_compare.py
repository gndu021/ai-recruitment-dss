"""Compare the rule-based and LLM CV extractors on both IE datasets.

Usage (from /backend):
    python -m evaluation.cv_compare               # offline, from the committed LLM response cache
    python -m evaluation.cv_compare --call-api    # fill cache misses (needs OPENAI_API_KEY)

v1 (English, answer keys): accuracy metrics from evaluation.cv_baseline for each extractor.
v2 (Turkish): accuracy against the DRAFT answer keys (status draft_pending_ie_review) plus
coverage, grounding, rejected LLM items and agreement between the two extractors.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from app import config
from app.modules.cv_parser import parse_cv, verify_snippets
from app.modules.cv_parser.llm_extractor import extract_cv_llm
from app.schemas.cv import ExtractedProfileData
from evaluation.cv_baseline import LLM_CACHE, evaluate, load_cases

ROOT = Path(__file__).resolve().parents[2]
V1 = ROOT / "sample_data" / "ie_dataset_v1"
V2 = ROOT / "sample_data" / "ie_dataset_v2"
OUT = Path(__file__).resolve().parent / "reports"
SECTIONS = ("skills", "projects", "education", "experience", "certificates")
FIELDS = ("tech_stack", "role", "summary")


def _llm(model: str, call_api: bool):
    def run(text: str):
        return extract_cv_llm(text, api_key=config.OPENAI_API_KEY if call_api else None, model=model,
                              cache_dir=LLM_CACHE / model)
    return run


def compare_v2(llm) -> dict:
    rows, rejected = [], Counter()
    found = {"rule_based": Counter(), "llm": Counter()}
    agree = Counter()
    grounding = {"rule_based": 0, "llm": 0}
    for path in sorted((V2 / "cv_txt").glob("*.txt")):
        text = path.read_text(encoding="utf-8")
        rb = parse_cv(text)
        lm, meta = llm(text)
        for name, prof in (("rule_based", rb), ("llm", lm)):
            ExtractedProfileData.model_validate(prof)
            grounding[name] += len(verify_snippets(prof, text))
            found[name].update(s for s in SECTIONS if prof["section_status"][s] == "verified")
        rejected.update(r["section"] for r in meta["rejected"])
        diffs = []
        same_sections = rb["section_status"] == lm["section_status"]
        agree["sections"] += same_sections
        if not same_sections:
            diffs.append({s: (rb["section_status"][s], lm["section_status"][s]) for s in SECTIONS
                          if rb["section_status"][s] != lm["section_status"][s]})
        same_count = len(rb["projects"]) == len(lm["projects"])
        agree["project_count"] += same_count
        if not same_count:
            diffs.append(f"projects: {len(rb['projects'])} vs {len(lm['projects'])}")
        else:
            for i, (a, b) in enumerate(zip(rb["projects"], lm["projects"])):
                for f in FIELDS:
                    agree["fields_total"] += 1
                    if a["field_status"][f] == b["field_status"][f]:
                        agree["fields_same"] += 1
                    else:
                        diffs.append(f"projects[{i}].{f}: {a['field_status'][f]} vs {b['field_status'][f]}")
        codes = lambda p: sorted({w["code"] for w in p["warnings"]})  # noqa: E731
        same_warn = codes(rb) == codes(lm)
        agree["warnings"] += same_warn
        if not same_warn:
            diffs.append(f"warnings: {codes(rb)} vs {codes(lm)}")
        rows.append({"cv": path.stem, "differences": diffs, "llm_rejected": meta["rejected"]})
    n = len(rows)
    return {
        "cvs": n,
        "sections_found": {k: dict(v) for k, v in found.items()},
        "grounding_failures": grounding,
        "llm_rejected_items": dict(rejected),
        "agreement": {
            "section_status": round(agree["sections"] / n, 4),
            "project_count": round(agree["project_count"] / n, 4),
            "project_field_status": round(agree["fields_same"] / agree["fields_total"], 4) if agree["fields_total"] else None,
            "warning_codes": round(agree["warnings"] / n, 4),
        },
        "disagreements": [r for r in rows if r["differences"] or r["llm_rejected"]],
    }


V1_METRICS = ("section_accuracy", "field_status_accuracy", "skill_evidence_recall")
LABELS = {"section_accuracy": "Section status accuracy", "field_status_accuracy": "Project field status accuracy",
          "skill_evidence_recall": "Skill evidence recall", "project_count_accuracy": "Project count accuracy"}


def _accuracy_table(res: dict, metrics) -> list[str]:
    lines = ["| Metric | rule_based_v2 | LLM |", "|---|---|---|"]
    for m in metrics:
        lines.append(f"| {LABELS[m]} | {_pct(res['rule_based'][m])} | {_pct(res['llm'][m])} |")
    a, b = res["rule_based"]["warnings_micro"], res["llm"]["warnings_micro"]
    lines.append(f"| Warnings precision / recall | {_pct(a['precision'])} / {_pct(a['recall'])} | "
                 f"{_pct(b['precision'])} / {_pct(b['recall'])} |")
    ua, ub = res["rule_based"]["unsupported_skills"], res["llm"]["unsupported_skills"]
    lines.append(f"| Unsupported skills precision / recall | {_pct(ua['precision'])} / {_pct(ua['recall'])} | "
                 f"{_pct(ub['precision'])} / {_pct(ub['recall'])} |")
    inv = lambda x: f"{sum(p['identical'] for p in x['invariance'])} / {len(x['invariance'])}"  # noqa: E731
    lines += [f"| Fairness pairs identical | {inv(res['rule_based'])} | {inv(res['llm'])} |",
              f"| Grounding failures | {len(res['rule_based']['grounding_failures'])} | "
              f"{len(res['llm']['grounding_failures'])} |"]
    return lines


def _pct(v):
    return "–" if v is None else f"{v:.1%}"


def to_markdown(r: dict) -> str:
    v1, v2 = r["v1"], r["v2"]
    lines = [f"# CV extractor comparison: rule-based vs LLM ({r['llm_model']})", "",
             "Generated by `python -m evaluation.cv_compare`. LLM outputs come from the committed response cache.", "",
             "## IE dataset v1 (English, 40 CVs with answer keys)", "",
             *_accuracy_table(v1, V1_METRICS),
              "", "## IE dataset v2 (Turkish, 40 CVs + 2 school-swap controls)", "",
              "Accuracy against the **draft** answer keys (pending IE review, "
              "`sample_data/ie_dataset_v2/answer_keys/`):", "",
              *_accuracy_table(r["v2_keys"], V1_METRICS + ("project_count_accuracy",)), "",
              "| Sections found | rule_based_v2 | LLM |", "|---|---|---|"]
    for s in SECTIONS:
        lines.append(f"| {s} | {v2['sections_found']['rule_based'].get(s, 0)} | {v2['sections_found']['llm'].get(s, 0)} |")
    g, a = v2["grounding_failures"], v2["agreement"]
    lines += [f"| grounding failures | {g['rule_based']} | {g['llm']} |", "",
              f"LLM items rejected by the grounding guard: {sum(v2['llm_rejected_items'].values())} "
              f"({', '.join(f'{k}: {v}' for k, v in v2['llm_rejected_items'].items()) or 'none'}).", "",
              "| Agreement between extractors | Value |", "|---|---|",
              f"| Same section status | {_pct(a['section_status'])} |",
              f"| Same number of projects | {_pct(a['project_count'])} |",
              f"| Same project field status | {_pct(a['project_field_status'])} |",
              f"| Same warning codes | {_pct(a['warning_codes'])} |", "",
              "### Disagreements (for human review)", ""]
    for d in v2["disagreements"]:
        extra = [f"rejected {x['section']} '{x['item']}' ({x['reason']})" for x in d["llm_rejected"]]
        lines.append(f"- **{d['cv']}**: " + "; ".join([str(x) for x in d["differences"]] + extra))
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", default=config.OPENAI_LLM_MODEL)
    ap.add_argument("--call-api", action="store_true")
    args = ap.parse_args()
    llm = _llm(args.model, args.call_api)
    cases = load_cases(V1)
    strip = lambda rep: {k: v for k, v in rep.items() if k != "per_case"}  # noqa: E731
    v2_cases = load_cases(V2)
    report = {"llm_model": args.model,
              "v1": {"rule_based": strip(evaluate(cases, parse_cv)),
                     "llm": strip(evaluate(cases, lambda t: llm(t)[0]))},
              "v2_keys": {"rule_based": strip(evaluate(v2_cases, parse_cv)),
                          "llm": strip(evaluate(v2_cases, lambda t: llm(t)[0]))},
              "v2": compare_v2(llm)}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "cv_extractor_comparison.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                                                      encoding="utf-8")
    (OUT / "cv_extractor_comparison.md").write_text(to_markdown(report), encoding="utf-8")
    print(to_markdown(report).split("### Disagreements")[0])


if __name__ == "__main__":
    main()

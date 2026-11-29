"""Scoring model contract tests: protect the IE-owned files in /rubrics from invalid edits."""
import copy
import json

import pytest

from app import config
from app.modules.scoring_engine import ScoringError, build_scoring_model, load_scoring_model
from app.schemas.rubric import REQUIRED_EXCLUSIONS, STANDARD_BANDS

RUBRICS = config.SCORING_MODEL_PATH.parent
MODEL = json.loads(config.SCORING_MODEL_PATH.read_text(encoding="utf-8"))
FILES = {ref["rubric"]: json.loads((RUBRICS / ref["rubric"]).read_text(encoding="utf-8"))
         for ref in MODEL["components"]}

# IE documents: CV checklist (6 criteria), interview answer key (4 dimensions), final 40/60.
IE_COMPONENT_WEIGHTS = {"cv": 0.40, "interview": 0.60}
IE_CRITERIA_WEIGHTS = {
    "cv": {"technical_skills": 0.25, "projects": 0.30, "experience": 0.15, "education": 0.15,
           "certificates": 0.10, "evidence_clarity": 0.05},
    "interview": {"technical_accuracy": 0.40, "problem_solving": 0.30, "software_fundamentals": 0.20,
                  "explanation_clarity": 0.10},
}


def test_baseline_model_is_valid():
    model = load_scoring_model(config.SCORING_MODEL_PATH)
    assert [c["id"] for c in model["components"]] == ["cv", "interview"]


def test_weights_match_ie_documents():
    model = load_scoring_model(config.SCORING_MODEL_PATH)
    assert {c["id"]: c["weight"] for c in model["components"]} == IE_COMPONENT_WEIGHTS
    for comp in model["components"]:
        assert {c["id"]: c["weight"] for c in comp["criteria"]} == IE_CRITERIA_WEIGHTS[comp["id"]]


def test_every_criterion_uses_the_four_standard_bands():
    for rubric in FILES.values():
        for c in rubric["criteria"]:
            assert [tuple(r["range"]) for r in c["scoring_rules"]] == list(STANDARD_BANDS)


def test_required_exclusions_present():
    assert REQUIRED_EXCLUSIONS <= {e["id"] for e in MODEL["excluded_criteria"]}
    assert {"age", "city", "gpa", "university_prestige"} <= REQUIRED_EXCLUSIONS


def _build(model_mut=None, file=None, file_mut=None):
    model, files = copy.deepcopy(MODEL), copy.deepcopy(FILES)
    if model_mut:
        model_mut(model)
    if file_mut:
        file_mut(files[file])
    return build_scoring_model(model, files)


CV, IV = "cv_rubric.json", "interview_rubric.json"


@pytest.mark.parametrize("name,model_mut,file,file_mut", [
    ("component weights do not sum to 1", lambda m: m["components"][0].update(weight=0.5), None, None),
    ("duplicate component id", lambda m: m["components"][1].update(id="cv"), None, None),
    ("required exclusion removed", lambda m: m["excluded_criteria"].pop(), None, None),
    ("city exclusion removed", lambda m: m.update(excluded_criteria=[e for e in m["excluded_criteria"]
                                                                     if e["id"] != "city"]), None, None),
    ("decision support disabled", lambda m: m["governance"].update(decision_support_only=False), None, None),
    ("final score rule missing", lambda m: m["governance"].pop("final_score_rule"), None, None),
    ("no component required", lambda m: [c.update(required_for_final=False) for c in m["components"]], None, None),
    ("rubric file missing", lambda m: m["components"][0].update(rubric="missing.json"), None, None),
    ("rubric for another component", lambda m: m["components"][0].update(rubric=IV), None, None),
    ("unknown top-level field", lambda m: m.update(auto_reject_threshold=40), None, None),
    ("criterion weights do not sum to 1", None, CV, lambda r: r["criteria"][0].update(weight=0.5)),
    ("negative weight", None, CV, lambda r: (r["criteria"][0].update(weight=-0.05),
                                             r["criteria"][1].update(weight=0.60))),
    ("duplicate criterion id", None, CV, lambda r: r["criteria"][1].update(id="technical_skills")),
    ("excluded attribute as criterion", None, CV, lambda r: r["criteria"][3].update(id="gpa")),
    ("same criterion id in two components", None, IV, lambda r: r["criteria"][0].update(id="projects")),
    ("CV criterion uses interview evidence", None, CV, lambda r: r["criteria"][0].update(
        evidence_sources=["cv", "interview"])),
    ("interview criterion uses CV evidence", None, IV, lambda r: r["criteria"][0].update(evidence_sources=["cv"])),
    ("old five-band layout", None, IV, lambda r: r["criteria"][0].update(scoring_rules=[
        {"range": b, "label": "x", "description": "x"} for b in ([0, 20], [21, 40], [41, 60], [61, 80], [81, 100])])),
    ("band gap", None, CV, lambda r: r["criteria"][0]["scoring_rules"][1].update(range=[22, 50])),
    ("bad version", None, CV, lambda r: r.update(version="v1")),
])
def test_invalid_models_rejected(name, model_mut, file, file_mut):
    with pytest.raises(ScoringError):
        _build(model_mut, file, file_mut)

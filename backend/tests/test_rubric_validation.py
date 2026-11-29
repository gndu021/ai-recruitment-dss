"""Rubric contract tests: protect the IE-owned rubric file from invalid edits."""
import copy
import json

import pytest
from pydantic import ValidationError

from app import config
from app.schemas.rubric import REQUIRED_EXCLUSIONS, STANDARD_BANDS, RubricDefinition

RAW = json.loads(config.RUBRIC_PATH.read_text(encoding="utf-8"))

# project_guide.md section 3.2
GUIDE_WEIGHTS = {"coding_exercise": 0.30, "technical_interview": 0.30, "relevant_projects": 0.20,
                 "cs_foundations": 0.10, "tech_communication": 0.10}


def mutated(fn):
    data = copy.deepcopy(RAW)
    fn(data)
    return data


def test_baseline_rubric_is_valid():
    RubricDefinition.model_validate(RAW)


def test_criteria_and_weights_match_project_guide():
    assert {c["id"]: c["weight"] for c in RAW["criteria"]} == GUIDE_WEIGHTS


def test_every_criterion_uses_the_four_standard_bands():
    for c in RAW["criteria"]:
        assert [tuple(r["range"]) for r in c["scoring_rules"]] == list(STANDARD_BANDS)


def test_all_required_exclusions_present():
    assert REQUIRED_EXCLUSIONS <= {e["id"] for e in RAW["excluded_criteria"]}


@pytest.mark.parametrize("name,mutation", [
    ("weights do not sum to 1", lambda d: d["criteria"][0].update(weight=0.5)),
    ("negative weight", lambda d: (d["criteria"][0].update(weight=-0.1), d["criteria"][1].update(weight=0.7))),
    ("duplicate id", lambda d: d["criteria"][1].update(id=d["criteria"][0]["id"])),
    ("excluded attribute used as criterion", lambda d: d["criteria"][4].update(id="university_prestige")),
    ("required exclusion removed", lambda d: d["excluded_criteria"].pop(0)),
    ("exclusion without reason", lambda d: d["excluded_criteria"][0].update(reason="")),
    ("scoring band gap", lambda d: d["criteria"][0]["scoring_rules"][1].update(range=[22, 50])),
    ("non-standard band boundary", lambda d: (d["criteria"][0]["scoring_rules"][1].update(range=[21, 60]),
                                              d["criteria"][0]["scoring_rules"][2].update(range=[61, 80]))),
    ("old five-band layout", lambda d: d["criteria"][0].update(scoring_rules=[
        {"range": r, "label": "x", "description": "x"} for r in ([0, 20], [21, 40], [41, 60], [61, 80], [81, 100])])),
    ("scoring bands stop before 100", lambda d: d["criteria"][0]["scoring_rules"].pop()),
    ("scoring band above 100", lambda d: d["criteria"][0]["scoring_rules"][-1].update(range=[81, 120])),
    ("unknown evidence source", lambda d: d["criteria"][0].update(evidence_sources=["social_media"])),
    ("decision support disabled", lambda d: d["governance"].update(decision_support_only=False)),
    ("human review disabled", lambda d: d["governance"].update(human_review_required=False)),
    ("bad version", lambda d: d.update(version="v2")),
    ("unknown top-level field", lambda d: d.update(auto_reject_threshold=40)),
    ("no criteria", lambda d: d.update(criteria=[])),
])
def test_invalid_rubrics_rejected(name, mutation):
    with pytest.raises(ValidationError):
        RubricDefinition.model_validate(mutated(mutation))

"""IE dataset v1 integrity + extractor regression floors (see evaluation/cv_baseline.py)."""
import json

import pytest

from app import config
from app.modules.cv_parser import parse_cv
from evaluation.cv_baseline import evaluate, load_cases

DATASET = config.ROOT / "sample_data" / "ie_dataset_v1"
KEYS = sorted((DATASET / "answer_keys").glob("*.json"))


def test_dataset_complete():
    assert len(KEYS) == 40
    assert len(list((DATASET / "txt").glob("*.txt"))) == 40
    assert len(list((DATASET / "pdf").glob("*.pdf"))) == 40


@pytest.mark.parametrize("path", KEYS, ids=lambda p: p.stem)
def test_answer_key_quotes_are_verbatim(path):
    key = json.loads(path.read_text(encoding="utf-8"))
    text = (DATASET / key["files"]["reference_txt"]).read_text(encoding="utf-8")
    assert all(e["quote"] in text for e in key["skill_evidence"])


def test_answer_key_bands_use_rubric_bands():
    allowed = {"0-20", "21-50", "51-80", "81-100", "not_verified"}
    for path in KEYS:
        assert set(json.loads(path.read_text())["expected_bands"].values()) <= allowed, path.name


@pytest.fixture(scope="module")
def report():
    return evaluate(load_cases(DATASET), parse_cv)


def test_safety_and_fairness_hold(report):
    assert report["contract_failures"] == {}
    assert report["grounding_failures"] == {}
    assert all(pair["identical"] for pair in report["invariance"]), report["invariance"]
    assert not any(row.get("injection_leaked_into_profile") for row in report["per_case"])


def test_quality_does_not_regress(report):
    # Floors set from the rule_based_v1 baseline; raise them as the extractor improves.
    assert report["section_accuracy"] >= 0.97
    assert report["field_status_accuracy"] >= 0.95
    assert report["skill_evidence_recall"] >= 0.95
    assert report["unsupported_skills"]["precision"] == 1.0
    assert report["unsupported_skills"]["recall"] == 1.0
    assert report["warnings_micro"]["precision"] >= 0.8
    assert report["warnings_micro"]["recall"] >= 0.8

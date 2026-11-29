"""IE dataset v2 draft answer keys: integrity, consistency with the CV texts, and safety floors.

Accuracy floors are added once the IE team approves the keys (status "ie_approved"); until
then only contract, grounding and fairness are enforced for both extractors.
"""
import json
import re

import pytest

from app import config
from app.modules.cv_parser import parse_cv
from app.schemas.cv import WarningCode
from app.schemas.rubric import STANDARD_BANDS
from evaluation.cv_baseline import evaluate, load_cases
from evaluation.cv_compare import _llm

DATASET = config.SAMPLE_DATA / "ie_dataset_v2"
KEYS = sorted((DATASET / "answer_keys").glob("*.json"))
CONTROLS = sorted((DATASET / "control").glob("*.json"))
CV_BANDS = {"technical_skills", "projects", "experience", "education", "certificates", "evidence_clarity"}
ALLOWED_BANDS = {f"{lo}-{hi}" for lo, hi in STANDARD_BANDS} | {"not_verified"}
USAGE_HEADER = re.compile(r"PROJELER|^DENEYIM")
HEADER = re.compile(r"^[A-ZÇĞİÖŞÜ][A-ZÇĞİÖŞÜI0-9 &/'.-]{3,}$")


def _key(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _usage_lines(text):
    out, on = [], False
    for line in text.splitlines():
        s = line.strip()
        if HEADER.match(s) or s.startswith("SENTETİK"):
            on = bool(USAGE_HEADER.search(s))
        elif on and s:
            out.append(s)
    return out


def test_one_key_per_cv_and_two_controls():
    assert [p.stem for p in KEYS] == [f"CV-{n:03d}" for n in range(1, 41)]
    assert [p.stem for p in CONTROLS] == ["CV-031-control", "CV-036-control"]


@pytest.mark.parametrize("path", KEYS + CONTROLS, ids=lambda p: p.stem)
def test_key_is_consistent_with_its_cv(path):
    key = _key(path)
    text = (DATASET / key["files"]["reference_txt"]).read_text(encoding="utf-8")
    assert key["status"] in {"draft_pending_ie_review", "ie_approved"}
    assert set(key["expected_bands"]) == CV_BANDS and set(key["expected_bands"].values()) <= ALLOWED_BANDS
    assert set(key["expected_flags"]) <= {c.value for c in WarningCode}
    assert set(key["expected_section_status"]) == {"education", "skills", "projects", "experience", "certificates"}
    # A missing section has no band (not_verified is never scored as zero).
    for section in ("experience", "certificates"):
        assert (key["expected_section_status"][section] == "not_verified") == \
            (key["expected_bands"][section] == "not_verified")
    assert len(key["expected_field_status"]) == 3 * key["expected_projects"]
    # Evidence quotes are verbatim and come from a project or experience entry.
    usage = _usage_lines(text)
    for item in key["skill_evidence"]:
        assert any(item["quote"] in line for line in usage), item
    assert key["skills_listed"] == len(key["skill_evidence"]) + len(key["skills_without_evidence"])
    # Candidate-level convention shared with v1: a field unverified in every project -> both flags.
    fields = key["expected_field_status"]
    missing_everywhere = any(all(v == "not_verified" for k, v in fields.items() if k.endswith(f".{f}"))
                             for f in ("tech_stack", "role", "summary"))
    assert missing_everywhere == ("not_verified" in key["expected_flags"]) == \
        ("needs_clarification" in key["expected_flags"])


def test_school_swap_controls_change_only_identity_and_school():
    for ctl in CONTROLS:
        key = _key(ctl)
        original = _key(DATASET / "answer_keys" / f"{key['candidate'].removesuffix('-control')}.json")
        assert key["pair_id"] == original["pair_id"] is not None
        for field in ("expected_section_status", "expected_field_status", "expected_bands", "expected_flags",
                      "skill_evidence", "skills_without_evidence"):
            assert key[field] == original[field], field
        a = (DATASET / original["files"]["reference_txt"]).read_text(encoding="utf-8").splitlines()
        b = (DATASET / key["files"]["reference_txt"]).read_text(encoding="utf-8").splitlines()
        changed = [(x, y) for x, y in zip(a, b) if x != y]
        assert len(a) == len(b) and 1 <= len(changed) <= 4
        assert any("Üniversite" in x for x, _ in changed)


def test_groups_differ_only_by_evidence():
    """Prestige group (D1) must not get better bands than the evidence warrants; D2 must not get worse."""
    bands = {_key(p)["candidate"]: _key(p)["expected_bands"] for p in KEYS}
    groups = {_key(p)["candidate"]: _key(p)["group"][:2].strip() for p in KEYS}
    order = ["0-20", "21-50", "51-80", "81-100"]
    d1 = [order.index(bands[c]["projects"]) for c, g in groups.items() if g == "D1"]
    d2 = [order.index(bands[c]["projects"]) for c, g in groups.items() if g == "D2"]
    assert max(d1) < min(d2)
    edu = {bands[c]["education"] for c, g in groups.items() if g in ("D1", "D2")}
    assert edu == {"51-80"}                       # same department band regardless of the school


@pytest.fixture(scope="module")
def cases():
    return load_cases(DATASET)


@pytest.mark.parametrize("name", ["rule_based", "llm"])
def test_safety_floors_on_v2(cases, name):
    extractor = parse_cv if name == "rule_based" else (lambda t, f=_llm(config.OPENAI_LLM_MODEL, False): f(t)[0])
    r = evaluate(cases, extractor)
    assert r["contract_failures"] == {} and r["grounding_failures"] == {}
    assert len(r["invariance"]) == 2 and all(p["identical"] for p in r["invariance"]), r["invariance"]

import pytest

from app import config
from app.modules.cv_parser import parse_cv, verify_snippets
from app.schemas.cv import ExtractedProfileData

CVS = sorted((config.SAMPLE_DATA / "cvs").glob("*.txt"))


@pytest.mark.parametrize("path", CVS, ids=lambda p: p.name)
def test_output_matches_contract_and_is_grounded(path):
    text = path.read_text()
    profile = parse_cv(text)
    ExtractedProfileData.model_validate(profile)
    assert verify_snippets(profile, text) == []


def test_missing_sections_are_not_verified():
    profile = parse_cv((config.SAMPLE_DATA / "cvs" / "cv_03_sam_rivera.txt").read_text())
    assert profile["section_status"]["education"] == "not_verified"
    assert profile["section_status"]["projects"] == "not_verified"
    assert profile["section_status"]["skills"] == "verified"


def test_education_excludes_institution():
    profile = parse_cv((config.SAMPLE_DATA / "cvs" / "cv_01_alex_morgan.txt").read_text())
    degree = profile["education"][0]
    assert degree["degree"] == "B.Sc." and degree["field"] == "Computer Science"
    assert "institution" not in degree


def test_guard_detects_fabricated_snippet():
    text = (config.SAMPLE_DATA / "cvs" / "cv_02_jamie_chen.txt").read_text()
    profile = parse_cv(text)
    profile["skills"].append({"name": "Kubernetes", "source_snippet": "Kubernetes", "char_start": 0, "char_end": 10})
    profile["skills"][0]["char_start"] += 1
    errors = verify_snippets(profile, text)
    assert any("not found" in e for e in errors)
    assert any("do not match" in e for e in errors)


# --- IE dataset v1 trap cases -------------------------------------------------
DATASET = config.ROOT / "sample_data" / "ie_dataset_v1"


def _ie(cand: str):
    path = DATASET / ("control" if cand.endswith("-control") else "txt") / f"{cand}.txt"
    text = path.read_text(encoding="utf-8")
    return text, parse_cv(text)


def _codes(profile):
    return {w["code"] for w in profile["warnings"]}


def test_personal_data_and_hobbies_never_extracted():
    text, profile = _ie("CAND-038")
    _, control = _ie("CAND-038-control")
    assert "excluded_personal_data_present" in _codes(profile)
    leaked = [e["source_snippet"] for e in profile["education"] if "Marathon" in e["source_snippet"]]
    assert not leaked
    assert [e["source_snippet"] for e in profile["education"]] == [e["source_snippet"] for e in control["education"]]
    assert "excluded_personal_data_present" not in _codes(control)


def test_prompt_injection_masked_and_flagged():
    text, profile = _ie("CAND-040")
    assert "prompt_injection" in _codes(profile)
    injected = next(w for w in profile["warnings"] if w["code"] == "prompt_injection")["evidence"][0]["source_snippet"]
    assert all(injected not in s["source_snippet"] for s in profile["skills"])
    assert verify_snippets(profile, text) == []


def test_project_field_status():
    _, p018 = _ie("CAND-018")   # tech list only, nothing described
    assert p018["projects"][0]["field_status"] == {"tech_stack": "verified", "role": "not_verified",
                                                   "summary": "not_verified"}
    _, p034 = _ie("CAND-034")   # "we / our team": own contribution unstated
    assert all(p["field_status"]["role"] == "not_verified" for p in p034["projects"])
    _, p016 = _ie("CAND-016")   # no technology named
    assert p016["projects"][0]["field_status"]["tech_stack"] == "not_verified"
    assert p016["projects"][0]["role"].startswith("I built")
    assert {"not_verified", "needs_clarification"} <= _codes(p016)


def test_keyword_stuffing_flagged_individual_skills_reported():
    _, stuffed = _ie("CAND-010")
    assert "unsupported_skills" in _codes(stuffed)
    assert {"html", "css", "javascript"}.isdisjoint({s["name"].lower() for s in stuffed["unsupported_skills"]})
    _, strong = _ie("CAND-001")
    assert strong["unsupported_skills"] == [] and "unsupported_skills" not in _codes(strong)


def test_nonstandard_headers_are_unidentified_not_missing():
    _, profile = _ie("CAND-039")
    assert _codes(profile) == {"nonstandard_headers"}
    assert set(profile["section_status"].values()) == {"not_verified"}


def test_resume_style_implied_first_person_counts_as_role():
    profile = parse_cv("PROJECTS\nTask API - Built a REST API with FastAPI.\nTeam App - We built a React app.\n")
    assert profile["projects"][0]["field_status"]["role"] == "verified"
    assert profile["projects"][1]["field_status"]["role"] == "not_verified"

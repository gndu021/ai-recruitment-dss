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

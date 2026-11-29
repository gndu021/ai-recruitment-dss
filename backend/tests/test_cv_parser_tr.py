"""Turkish CV support (IE dataset v2): headers, multi-line blocks, certificates, exclusions.

Expectations below were checked by hand against sample_data/ie_dataset_v2/cv_txt.
"""
import pytest

from app import config
from app.modules.cv_parser import extract_pdf_text, parse_cv, verify_snippets
from app.schemas.cv import ExtractedProfileData

DATASET = config.SAMPLE_DATA / "ie_dataset_v2"
TXT = sorted((DATASET / "cv_txt").glob("*.txt"))


def _parse(cid):
    text = (DATASET / "cv_txt" / f"{cid}.txt").read_text(encoding="utf-8")
    return parse_cv(text), text


@pytest.mark.parametrize("path", TXT, ids=lambda p: p.stem)
def test_every_v2_cv_is_valid_grounded_and_free_of_excluded_data(path):
    text = path.read_text(encoding="utf-8")
    profile = parse_cv(text)
    ExtractedProfileData.model_validate(profile)
    assert verify_snippets(profile, text) == []
    for section in ("skills", "projects", "education"):
        assert profile["section_status"][section] == "verified", section
    # Institution, GPA/GNO, graduation year, age and contact data are never extracted as education.
    for item in profile["education"]:
        assert not any(s in item["source_snippet"] for s in ("Üniversite", "GNO", "Mezuniyet", "yaş", "@"))
    # Languages (natural-language fluency is excluded) never become skills.
    assert not any("Ana dil" in s["name"] or "İngilizce" in s["name"] for s in profile["skills"])


def test_section_counts_match_the_dataset():
    profiles = [parse_cv(p.read_text(encoding="utf-8")) for p in TXT]
    count = lambda s: sum(p["section_status"][s] == "verified" for p in profiles)  # noqa: E731
    texts = [p.read_text(encoding="utf-8") for p in TXT]
    assert count("experience") == sum("DENEYIM" in t for t in texts) == 25
    assert count("certificates") == sum("SERTIFIKALAR" in t for t in texts) == 31


def test_strong_cv_blocks():
    p, _ = _parse("CV-001")
    assert [x["title"] for x in p["projects"]] == ["Kütüphane Yönetim API’si", "Etkinlik Kayıt Servisi"]
    first = p["projects"][0]
    assert first["tech_stack"][:3] == ["Java", "Spring Boot", "PostgreSQL"] and "JUnit" in first["tech_stack"]
    assert first["role"].startswith("Ödünç alma/iade akışını tasarladım")
    assert "170 ms" in first["summary"]                       # wrapped description kept verbatim
    assert all(x["field_status"] == {"tech_stack": "verified", "role": "verified", "summary": "verified"}
               for x in p["projects"])
    assert [(e["title"], e["summary"].startswith("REST servislerinde")) for e in p["experience"]] == [
        ("Backend Stajyeri — Verida Yazılım", True)]
    assert [(e["degree"], e["field"]) for e in p["education"]] == [(None, "Bilgisayar Mühendisliği")]
    assert [c["name"] for c in p["certificates"]] == ["SQL ile Veri Yönetimi"]
    assert "uygulamalı eğitim (2024)" in p["certificates"][0]["source_snippet"]   # continuation line
    assert [s["name"] for s in p["skills"]][:3] == ["Java", "Spring Boot", "Python"]
    assert p["warnings"] == []


def test_project_without_tech_line():
    p, _ = _parse("CV-023")
    assert [x["title"] for x in p["projects"]] == ["Otomasyon Projesi"]
    proj = p["projects"][0]
    assert proj["role"] == "Bir kurum içi otomasyon yazılımı geliştirdim."
    assert proj["field_status"]["tech_stack"] == "not_verified"
    assert any(w["code"] == "needs_clarification" for w in p["warnings"])


def test_team_only_wording_is_not_the_candidates_role():
    p, _ = _parse("CV-024")
    assert [x["title"] for x in p["projects"]] == ["Etkinlik Sistemi", "Mobil Uygulama"]
    assert all(x["role"] is None and x["summary"] for x in p["projects"])   # "geliştirdik", "tasarladık"
    assert any("projects[*].role" in w["message"] for w in p["warnings"] if w["code"] == "not_verified")


def test_keyword_stuffing_detected():
    p, _ = _parse("CV-011")
    assert any(w["code"] == "unsupported_skills" for w in p["warnings"])
    assert {"Kubernetes", "Rust", "TensorFlow"} <= {u["name"] for u in p["unsupported_skills"]}


def test_dotless_capital_i_headers_are_recognised():
    text = "TEKNIK BECERILER\n• Python\nSEÇILI PROJELER\nAPI\nPython · FastAPI\nUç noktaları yazdım.\nEĞITIM\nYazılım Mühendisliği\n"
    p = parse_cv(text)
    assert {k for k, v in p["section_status"].items() if v == "verified"} == {"skills", "projects", "education"}


def test_pdf_text_matches_reference_txt():
    """The app's PDF extraction is the same code that produced the reference texts."""
    for cid in ("CV-001", "CV-023"):
        assert extract_pdf_text(DATASET / "cv_pdf" / f"{cid}.pdf") == \
            (DATASET / "cv_txt" / f"{cid}.txt").read_text(encoding="utf-8")

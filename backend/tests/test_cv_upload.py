"""POST /candidates/{id}/parse-cv."""
import pytest
from fastapi.testclient import TestClient

from app import config
from app.database import SessionLocal
from app.main import app
from app.models import AuditLog

API = "/api/v1"
V2 = config.SAMPLE_DATA / "ie_dataset_v2"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STORAGE_PATH", tmp_path)
    return tmp_path


def _new_candidate(client):
    r = client.post(f"{API}/candidates", json={"consent_verified": True})
    assert r.json()["status"] == "uploaded"
    return r.json()["id"]


def _post(client, cid, **kwargs):
    return client.post(f"{API}/candidates/{cid}/parse-cv", **kwargs)


def test_pdf_upload_is_extracted_parsed_stored_and_audited(client, storage):
    cid = _new_candidate(client)
    pdf = (V2 / "cv_pdf" / "CV-001.pdf").read_bytes()
    r = _post(client, cid, files={"file": ("cv.pdf", pdf, "application/pdf")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "parsed"
    assert body["cv_text"] == (V2 / "cv_txt" / "CV-001.txt").read_text(encoding="utf-8")
    profile = body["extracted_profile"]
    assert profile["extractor"] == "rule_based_v2"
    assert profile["section_status"] == {"skills": "verified", "projects": "verified", "education": "verified",
                                         "experience": "verified", "certificates": "verified"}
    assert profile["certificates"][0]["name"] == "SQL ile Veri Yönetimi"
    assert (storage / "candidates" / cid / "cv" / "cv.pdf").read_bytes() == pdf

    with SessionLocal() as db:
        entry = db.query(AuditLog).filter_by(action="cv_parsed", entity_type="extracted_profile") \
            .order_by(AuditLog.created_at.desc()).first()
        assert entry.after["source"] == "file" and len(entry.after["file_sha256"]) == 64
        assert entry.after["extractor"] == "rule_based_v2"


def test_text_upload_and_reparse_replaces_profile(client, storage):
    cid = _new_candidate(client)
    first = _post(client, cid, data={"cv_text": "SKILLS\nPython\n"}).json()["extracted_profile"]
    assert first["section_status"]["projects"] == "not_verified"
    txt = (V2 / "cv_txt" / "CV-005.txt").read_bytes()
    second = _post(client, cid, files={"file": ("cv.txt", txt, "text/plain")}).json()["extracted_profile"]
    assert second["section_status"]["projects"] == "verified"
    assert [p["title"] for p in second["projects"]] == ["Stok ve Satış Yönetimi", "Randevu Planlama"]
    with SessionLocal() as db:
        entry = db.query(AuditLog).filter_by(action="cv_parsed").order_by(AuditLog.created_at.desc()).first()
        assert entry.before["section_status"]["projects"] == "not_verified"


@pytest.mark.parametrize("kwargs", [
    {},
    {"data": {"cv_text": "   "}},
    {"files": {"file": ("cv.docx", b"PK..", "application/octet-stream")}},
    {"files": {"file": ("cv.pdf", b"not a pdf", "application/pdf")}},
    {"files": {"file": ("cv.txt", "SKILLS".encode("utf-16"), "text/plain")}},
    {"files": {"file": ("cv.txt", b"SKILLS", "text/plain")}, "data": {"cv_text": "SKILLS"}},
])
def test_invalid_requests_are_rejected_and_nothing_is_kept(client, storage, kwargs):
    cid = _new_candidate(client)
    assert _post(client, cid, **kwargs).status_code == 422
    assert not list(storage.rglob("cv.*"))
    assert client.get(f"{API}/candidates/{cid}").json()["extracted_profile"] is None

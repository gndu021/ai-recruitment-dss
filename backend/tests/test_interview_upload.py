"""POST /candidates/{id}/analyze-interview and GET /candidates/{id}/interview-media."""
import shutil

import pytest
from fastapi.testclient import TestClient

from app import config
from app.api.v1 import candidates as candidates_router
from app.database import SessionLocal
from app.main import app
from app.models import AuditLog
from app.modules.interview_analyzer import SttError

API = "/api/v1"
SAMPLE_AUDIO = config.SAMPLE_DATA / "ie_dataset_v2" / "interviews" / "audio" / "CV-001.mp3"
SEGMENTS = [
    {"start_sec": 0.5, "end_sec": 9.0, "speaker": "interviewer", "text": "Hangi veri yapısını seçersin?",
     "asr_confidence": 0.9, "speaker_source": "heuristic", "uncertainty_reasons": []},
    {"start_sec": 9.6, "end_sec": 20.0, "speaker": "candidate", "text": "Hash map kullanırım, erişim O(1) olur.",
     "asr_confidence": 0.9, "speaker_source": "heuristic", "uncertainty_reasons": []},
    {"start_sec": 20.5, "end_sec": 23.0, "speaker": "candidate", "text": "Teşekkür ederim.",
     "asr_confidence": 0.9, "speaker_source": "heuristic", "uncertainty_reasons": ["speaker_inferred_by_alternation"]},
]


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STORAGE_PATH", tmp_path)
    return tmp_path


@pytest.fixture
def fake_stt(monkeypatch):
    calls = []

    def fake(media_path):
        calls.append(media_path)
        return [dict(s) for s in SEGMENTS], {"model": "whisper-1", "text": "…", "words": []}
    monkeypatch.setattr(candidates_router, "_run_stt", lambda path: fake(path))
    return calls


def _new_candidate(client):
    return client.post(f"{API}/candidates", json={"consent_verified": True}).json()["id"]


def _upload(client, cid, name="interview.mp3", data=None):
    content = data if data is not None else SAMPLE_AUDIO.read_bytes()
    return client.post(f"{API}/candidates/{cid}/analyze-interview", files={"file": (name, content, "audio/mpeg")})


def test_recording_is_stored_transcribed_analyzed_and_audited(client, storage, fake_stt):
    cid = _new_candidate(client)
    r = _upload(client, cid)
    assert r.status_code == 200, r.text
    analysis = r.json()["interview_analysis"]
    assert [s["speaker"] for s in analysis["transcript_segments"]] == ["interviewer", "candidate", "candidate"]
    hash_map = next(o for o in analysis["rubric_observations"] if "hash map" in o["matched_keywords"])
    assert hash_map["timestamp_start"] == 9.6 and hash_map["requires_human_review"] is True
    guessed = [o for o in analysis["rubric_observations"] if o["evidence_quote"] == "Teşekkür ederim."]
    assert all("speaker_inferred_by_alternation" in o["uncertainty_reasons"] for o in guessed)

    folder = storage / "candidates" / cid / "interview"
    assert (folder / "recording.mp3").read_bytes() == SAMPLE_AUDIO.read_bytes()
    assert (folder / "whisper_response.json").is_file() and not list(folder.glob("*.part"))

    media = client.get(f"{API}/candidates/{cid}/interview-media")
    assert media.status_code == 200 and media.headers["content-type"] == "audio/mpeg"
    assert media.headers["content-disposition"].startswith("inline")
    assert client.get(f"{API}/candidates/{cid}/interview-media", headers={"Range": "bytes=0-99"}).status_code == 206

    with SessionLocal() as db:
        entry = db.query(AuditLog).filter_by(action="interview_analyzed", entity_type="interview_analysis") \
            .order_by(AuditLog.created_at.desc()).first()
        assert entry.after["source"] == "recording" and entry.after["segments_flagged"] == 1
        assert len(entry.after["media_sha256"]) == 64 and entry.after["stt_model"] == "whisper-1"


def test_reupload_replaces_previous_recording(client, storage, fake_stt):
    cid = _new_candidate(client)
    assert _upload(client, cid, "first.wav", b"RIFF-fake").status_code == 200
    assert _upload(client, cid, "second.mp3").status_code == 200
    files = sorted(p.name for p in (storage / "candidates" / cid / "interview").iterdir())
    assert files == ["recording.mp3", "whisper_response.json"]


def test_transcript_text_alternative(client, storage):
    cid = _new_candidate(client)
    text = "[00:00:01] Interviewer: Index nedir?\n[00:00:05] Candidate: Sanırım indeks aramayı hızlandırır."
    r = client.post(f"{API}/candidates/{cid}/analyze-interview", data={"transcript_text": text})
    assert r.status_code == 200
    obs = r.json()["interview_analysis"]["rubric_observations"]
    assert obs and all("hedged_language" in o["uncertainty_reasons"] for o in obs)
    assert client.get(f"{API}/candidates/{cid}/interview-media").status_code == 404


@pytest.mark.parametrize("kwargs,status", [
    ({}, 422),                                                                       # nothing sent
    ({"data": {"transcript_text": "no timestamps here"}}, 422),                      # unparseable transcript
    ({"files": {"file": ("cv.pdf", b"%PDF", "application/pdf")}}, 422),              # wrong type
    ({"files": {"file": ("empty.mp3", b"", "audio/mpeg")}}, 422),                    # empty file
    ({"files": {"file": ("a.mp3", b"x", "audio/mpeg")}, "data": {"transcript_text": "[00:00:01] A: b"}}, 422),
])
def test_invalid_requests(client, storage, fake_stt, kwargs, status):
    cid = _new_candidate(client)
    assert client.post(f"{API}/candidates/{cid}/analyze-interview", **kwargs).status_code == status
    assert not fake_stt


def test_upload_size_limit(client, storage, fake_stt, monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 0)
    cid = _new_candidate(client)
    assert _upload(client, cid).status_code == 413
    assert not list(storage.rglob("recording*"))


def test_missing_api_key_returns_503_and_keeps_nothing(client, storage, monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", None)

    def no_key(*args, **kwargs):
        raise SttError("OPENAI_API_KEY is not set")
    monkeypatch.setattr(candidates_router, "transcribe", no_key)
    cid = _new_candidate(client)
    r = _upload(client, cid)
    assert r.status_code == 503 and "OPENAI_API_KEY" in r.json()["detail"]
    assert not list(storage.rglob("recording*"))


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_unreadable_media_returns_422(client, storage, monkeypatch):
    """ffmpeg runs locally before any Whisper call, so a broken file never reaches the API."""
    monkeypatch.setattr(config, "OPENAI_API_KEY", "test-key")
    cid = _new_candidate(client)
    r = _upload(client, cid, "broken.mp4", b"not really a video")
    assert r.status_code == 422 and "Could not read the recording" in r.json()["detail"]
    assert not list(storage.rglob("recording*"))


def test_unknown_candidate_404(client, storage, fake_stt):
    r = _upload(client, "00000000-0000-0000-0000-000000000000")
    assert r.status_code == 404

"""Light JWT auth, two roles, separation of duties, user CLI."""
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import select

from app import config
from app.auth import hash_password, verify_password
from app.database import SessionLocal
from app.models import AuditLog, User
from app.users import main as users_cli
from conftest import API, PASSWORD, login


def test_password_hashing():
    stored = hash_password("s3cret-password", iterations=1000)
    assert stored.startswith("pbkdf2_sha256$1000$") and "s3cret" not in stored
    assert verify_password("s3cret-password", stored) and not verify_password("wrong-password", stored)
    assert hash_password("s3cret-password", iterations=1000) != stored            # random salt
    with pytest.raises(ValueError):
        hash_password("short")


def test_login_and_me(anon):
    r = anon.post(f"{API}/auth/login", json={"username": "reviewer", "password": PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer" and body["user"] == {"username": "reviewer", "full_name": None,
                                                              "role": "hr_reviewer"}
    me = anon.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json()["role"] == "hr_reviewer"
    assert "password" not in str(me.json())


def test_failed_login_is_generic_and_audited(anon):
    wrong = anon.post(f"{API}/auth/login", json={"username": "reviewer", "password": "nope-nope"})
    unknown = anon.post(f"{API}/auth/login", json={"username": "ghost", "password": "nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["detail"] == unknown.json()["detail"]                    # no user enumeration
    with SessionLocal() as db:
        assert db.query(AuditLog).filter_by(action="login_failed", entity_id="ghost").count() >= 1


@pytest.mark.parametrize("token", [
    "not-a-jwt",
    jwt.encode({"sub": "reviewer", "role": "hr_reviewer", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
               "some-other-secret-that-is-long-enough-123456", algorithm="HS256"),
    jwt.encode({"sub": "reviewer", "role": "hr_reviewer", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
               "test-secret-not-for-production-0123456789abcdef", algorithm="HS256"),
])
def test_invalid_or_expired_tokens_rejected(anon, token):
    assert anon.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_role_in_token_cannot_escalate(anon):
    """The role is read from the database, not trusted from the token payload."""
    forged = jwt.encode({"sub": "reviewer", "role": "ie_admin",
                         "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
                        config.JWT_SECRET, algorithm="HS256")
    r = anon.put(f"{API}/rubrics/active", headers={"Authorization": f"Bearer {forged}"},
                 json={"component_weights": {"cv": 0.5, "interview": 0.5}, "reason": "forged role in token"})
    assert r.status_code == 403


WRITE_CALLS = [
    ("post", "/candidates", {"json": {"consent_verified": True}}),
    ("post", "/candidates/{cid}/parse-cv", {"data": {"cv_text": "SKILLS\nPython"}}),
    ("post", "/candidates/{cid}/analyze-interview", {"data": {"transcript_text": "[00:00:01] Candidate: hi"}}),
    ("post", "/candidates/{cid}/score", {"json": {"ratings": {}}}),
    ("patch", "/candidates/{cid}/override",
     {"json": {"component_id": "cv", "criterion_id": "projects", "human_final_score": 50, "reason": "test reason for override"}}),
]


@pytest.mark.parametrize("method,path,kwargs", WRITE_CALLS, ids=[c[1] for c in WRITE_CALLS])
def test_candidate_writes_require_reviewer(anon, client, admin_headers, method, path, kwargs):
    cid = client.get(f"{API}/candidates").json()[0]["id"]
    url = f"{API}{path.format(cid=cid)}"
    assert getattr(anon, method)(url, **kwargs).status_code == 401
    # Separation of duties: the IE/Admin who sets weights cannot change candidate data or scores.
    assert getattr(anon, method)(url, headers=admin_headers, **kwargs).status_code == 403


def test_rubric_change_requires_ie_admin(anon, reviewer_headers):
    body = {"component_weights": {"cv": 0.5, "interview": 0.5}, "reason": "reviewer attempt"}
    assert anon.put(f"{API}/rubrics/active", json=body).status_code == 401
    assert anon.put(f"{API}/rubrics/active", json=body, headers=reviewer_headers).status_code == 403


def test_reads_open_until_login_screen_exists(anon, monkeypatch):
    assert anon.get(f"{API}/candidates").status_code == 200
    assert anon.get(f"{API}/rubrics/active").status_code == 200
    monkeypatch.setattr(config, "AUTH_REQUIRED_FOR_READS", True)
    assert anon.get(f"{API}/candidates").status_code == 401
    assert anon.get(f"{API}/rubrics/active").status_code == 401
    assert anon.get(f"{API}/candidates", headers=login(anon, "ieadmin")).status_code == 200


def test_audit_log_endpoint_is_staff_only(anon, admin_headers):
    assert anon.get(f"{API}/audit-logs").status_code == 401
    rows = anon.get(f"{API}/audit-logs", params={"action": "login", "limit": 5}, headers=admin_headers).json()
    assert rows and all(r["action"] == "login" for r in rows)


def test_writes_record_the_acting_user(client):
    cid = client.post(f"{API}/candidates", json={"consent_verified": True}).json()["id"]
    with SessionLocal() as db:
        entry = db.query(AuditLog).filter_by(action="candidate_created", entity_id=cid).one()
        assert (entry.actor, entry.actor_role) == ("reviewer", "hr_reviewer")


def test_deactivated_user_loses_access(anon, monkeypatch, capsys):
    monkeypatch.setenv("DSS_PASSWORD", "temporary-pass-123")
    users_cli(["create", "tempuser", "--role", "hr_reviewer"])
    headers = login(anon, "tempuser", "temporary-pass-123")
    assert anon.get(f"{API}/auth/me", headers=headers).status_code == 200
    users_cli(["deactivate", "tempuser"])
    assert anon.get(f"{API}/auth/me", headers=headers).status_code == 401
    assert anon.post(f"{API}/auth/login", json={"username": "tempuser", "password": "temporary-pass-123"}) \
        .status_code == 401
    with SessionLocal() as db:
        assert db.scalar(select(User).where(User.username == "tempuser")).is_active is False
    users_cli(["list"])
    assert "tempuser" in capsys.readouterr().out

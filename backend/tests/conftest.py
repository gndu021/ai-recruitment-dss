"""Isolated temporary database for the whole test session, plus authenticated clients."""
import os
import tempfile
from pathlib import Path

import pytest

_tmp = Path(tempfile.mkdtemp(prefix="dss-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["SEED_SAMPLE_DATA"] = "true"
os.environ["JWT_SECRET"] = "test-secret-not-for-production-0123456789abcdef"
os.environ["PASSWORD_HASH_ITERATIONS"] = "1000"      # fast hashing in tests only
os.environ["AUTH_REQUIRED_FOR_READS"] = "false"

API = "/api/v1"
PASSWORD = "correct-horse-battery"
USERS = {"reviewer": "hr_reviewer", "reviewer2": "hr_reviewer", "ieadmin": "ie_admin"}


def _ensure_users():
    from sqlalchemy import select

    from app.auth import hash_password
    from app.database import SessionLocal
    from app.models import User, UserRole
    with SessionLocal() as db:
        for username, role in USERS.items():
            if not db.scalar(select(User).where(User.username == username)):
                db.add(User(username=username, role=UserRole(role), password_hash=hash_password(PASSWORD)))
        db.commit()


def login(client, username: str, password: str = PASSWORD) -> dict:
    r = client.post(f"{API}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def app_client():
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as c:
        _ensure_users()
        yield c


@pytest.fixture(scope="session")
def reviewer_headers(app_client):
    return login(app_client, "reviewer")


@pytest.fixture(scope="session")
def admin_headers(app_client):
    return login(app_client, "ieadmin")


@pytest.fixture(scope="session")
def client(app_client, reviewer_headers):
    """Logged in as an HR reviewer (default for candidate workflow tests)."""
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app, headers=reviewer_headers) as c:
        yield c


@pytest.fixture(scope="session")
def anon(app_client):
    return app_client

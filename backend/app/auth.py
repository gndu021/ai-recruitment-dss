"""Light JWT auth with two roles (CLAUDE.md 0.1). No sign-up or password reset: accounts are
created by an administrator with `python -m app.users`.

Passwords: PBKDF2-HMAC-SHA256 with a per-user salt (standard library, no extra dependency).
Tokens: HS256 JWT carrying the username and role, signed with JWT_SECRET.
"""
import base64
import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .database import get_db
from .models import User, UserRole

log = logging.getLogger(__name__)
ALGORITHM = "HS256"
MIN_PASSWORD_LENGTH = 8
_bearer = HTTPBearer(auto_error=False)
_fallback_secret = None


def _secret() -> str:
    global _fallback_secret
    if config.JWT_SECRET:
        if len(config.JWT_SECRET) < 32:
            log.warning("JWT_SECRET is shorter than 32 characters; use a long random value")
        return config.JWT_SECRET
    if _fallback_secret is None:
        log.warning("JWT_SECRET is not set; using a random per-process secret (development only)")
        _fallback_secret = secrets.token_urlsafe(48)
    return _fallback_secret


def hash_password(password: str, iterations: int | None = None) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    iterations = iterations or config.PASSWORD_HASH_ITERATIONS
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return f"pbkdf2_sha256${iterations}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt, digest = stored.split("$")
    except ValueError:
        return False
    if scheme != "pbkdf2_sha256":
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt), int(iterations))
    return hmac.compare_digest(candidate, base64.b64decode(digest))


# Equalises timing between "unknown user" and "wrong password".
_DUMMY_HASH = None


def authenticate(db: Session, username: str, password: str) -> User | None:
    global _DUMMY_HASH
    user = db.scalar(select(User).where(User.username == username))
    if user is None or not user.is_active:
        _DUMMY_HASH = _DUMMY_HASH or hash_password("dummy-password")
        verify_password(password, _DUMMY_HASH)
        return None
    return user if verify_password(password, user.password_hash) else None


def create_token(user: User) -> tuple[str, int]:
    expires = config.JWT_EXPIRE_MINUTES * 60
    now = datetime.now(timezone.utc)
    payload = {"sub": user.username, "role": user.role.value, "iat": now, "exp": now + timedelta(seconds=expires)}
    return jwt.encode(payload, _secret(), algorithm=ALGORITHM), expires


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def _user_from_token(token: str, db: Session) -> User:
    try:
        payload = jwt.decode(token, _secret(), algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Token expired; log in again")
    except jwt.InvalidTokenError:
        raise _unauthorized("Invalid token")
    user = db.scalar(select(User).where(User.username == payload["sub"]))
    if user is None or not user.is_active:
        raise _unauthorized("User not found or deactivated")
    return user


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
                 db: Session = Depends(get_db)) -> User:
    if creds is None:
        raise _unauthorized("Authentication required")
    return _user_from_token(creds.credentials, db)


def require_roles(*roles: UserRole):
    allowed = {r.value for r in roles}

    def dependency(user: User = Depends(current_user)) -> User:
        if user.role.value not in allowed:
            raise HTTPException(403, f"This action requires role: {', '.join(sorted(allowed))}")
        return user
    return dependency


def reader(creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
           db: Session = Depends(get_db)) -> User | None:
    """Read access: open while AUTH_REQUIRED_FOR_READS is false, any valid token otherwise.
    A token that is sent is always validated."""
    if creds is not None:
        return _user_from_token(creds.credentials, db)
    if config.AUTH_REQUIRED_FOR_READS:
        raise _unauthorized("Authentication required")
    return None


reviewer = require_roles(UserRole.hr_reviewer)
ie_admin = require_roles(UserRole.ie_admin)
any_staff = require_roles(UserRole.hr_reviewer, UserRole.ie_admin)

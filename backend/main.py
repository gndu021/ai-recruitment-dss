"""Shim so `uvicorn main:app` works from /backend as well as `app.main:app`."""
from app.main import app  # noqa: F401

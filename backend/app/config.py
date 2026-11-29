"""Application settings loaded from environment (.env)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
load_dotenv(ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BACKEND / 'recruitment_dss.db'}")
STORAGE_PATH = Path(os.getenv("STORAGE_PATH", ROOT / "storage"))
SCORING_MODEL_PATH = Path(os.getenv("SCORING_MODEL_PATH", ROOT / "rubrics" / "scoring_model.json"))
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "500"))
SAMPLE_DATA = ROOT / "sample_data"
SEED_SAMPLE_DATA = os.getenv("SEED_SAMPLE_DATA", "true").lower() == "true"

# Provider settings (OpenAI for LLM + Whisper STT). Used by feature branches.
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_LLM_MODEL = os.getenv("OPENAI_LLM_MODEL", "gpt-4o-mini")
OPENAI_STT_MODEL = os.getenv("OPENAI_STT_MODEL", "whisper-1")
# CV extractor used by POST /candidates/{id}/parse-cv: "rule_based" or "llm" (see
# backend/evaluation/reports/cv_extractor_comparison.md before switching).
CV_EXTRACTOR = os.getenv("CV_EXTRACTOR", "rule_based")
STT_LANGUAGE = os.getenv("STT_LANGUAGE", "tr")
# Generic software vocabulary passed to Whisper as a spelling hint (e.g. "SQL" instead of "sekule").
# Deliberately NOT built from rubric keywords, so transcription is not biased towards scored terms.
STT_VOCABULARY_PROMPT = os.getenv("STT_VOCABULARY_PROMPT", (
    "Yazılım geliştirici teknik mülakatı. Terimler: API, REST, HTTP, SQL, PostgreSQL, veritabanı, "
    "transaction, index, cache, hash map, Git, branch, pull request, CI, unit test, Python, Java, "
    "JavaScript, React, Docker, endpoint, JSON, log, debug, O(1)."))

# Auth (light JWT, two roles). JWT_SECRET must be set outside local development; without it a
# random secret is generated per process (tokens then stop working after a restart).
JWT_SECRET = os.getenv("JWT_SECRET")
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))
PASSWORD_HASH_ITERATIONS = int(os.getenv("PASSWORD_HASH_ITERATIONS", "600000"))
# Read endpoints require a token by default (the frontend has a login screen). "false" opens
# them for local API experiments only.
AUTH_REQUIRED_FOR_READS = os.getenv("AUTH_REQUIRED_FOR_READS", "true").lower() == "true"

API_V1_PREFIX = "/api/v1"
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")

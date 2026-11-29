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
SAMPLE_DATA = ROOT / "sample_data"
SEED_SAMPLE_DATA = os.getenv("SEED_SAMPLE_DATA", "true").lower() == "true"

# Provider settings (OpenAI for LLM + Whisper STT). Used by feature branches.
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_LLM_MODEL = os.getenv("OPENAI_LLM_MODEL")
OPENAI_STT_MODEL = os.getenv("OPENAI_STT_MODEL", "whisper-1")

API_V1_PREFIX = "/api/v1"
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")

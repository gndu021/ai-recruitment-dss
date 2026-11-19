"""Application settings loaded from environment (.env)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{ROOT / 'backend' / 'recruitment_dss.db'}")
STORAGE_PATH = Path(os.getenv("STORAGE_PATH", ROOT / "storage"))
RUBRIC_PATH = ROOT / "rubrics" / "junior_developer_rubric.json"
SAMPLE_DATA = ROOT / "sample_data"

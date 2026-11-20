"""Validate a rubric file: python -m app.modules.scoring_engine ../rubrics/junior_developer_rubric.json"""
import sys

from .engine import ScoringError, load_rubric

try:
    rubric = load_rubric(sys.argv[1])
except ScoringError as e:
    sys.exit(str(e))
print(f"Rubric OK: {rubric['rubric_id']} v{rubric['version']}")

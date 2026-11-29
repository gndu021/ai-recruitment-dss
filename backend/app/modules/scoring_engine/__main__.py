"""Validate the scoring model: python -m app.modules.scoring_engine ../rubrics/scoring_model.json"""
import sys

from .engine import ScoringError, load_scoring_model

try:
    model = load_scoring_model(sys.argv[1])
except ScoringError as e:
    sys.exit(str(e))
parts = ", ".join(f"{c['id']} {c['weight']:.2f} ({len(c['criteria'])} criteria, v{c['rubric_version']})"
                  for c in model["components"])
print(f"Scoring model OK: {model['model_id']} v{model['version']} -> {parts}")

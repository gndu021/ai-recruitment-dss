# Rubrics (for Industrial Engineering team)

Edit `junior_developer_rubric.json` to change weights, band descriptions, or keywords.

Rules (enforced by the backend at load time):
1. All `criteria[].weight` values must sum to **1.0**.
2. Scores per criterion are **0-100**.
3. Never add a criterion whose `id` appears in `excluded_criteria` (university prestige, hobbies, accent, inferred personality, emotional appearance).
4. Bump `version` on every change and note it in your PR.

Validate: `cd backend && python -m app.modules.scoring_engine.engine ../rubrics/junior_developer_rubric.json`

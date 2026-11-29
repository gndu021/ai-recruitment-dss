# Scoring model (for the Industrial Engineering team)

Two-stage weighted sum: `final = Σ_k W_k · S_k`, `S_k = Σ_j w_kj · r_kj` (project_guide.md 3.1).

| File | What you edit |
|---|---|
| `scoring_model.json` | Component weights (CV 0.40, interview 0.60), excluded attributes, governance, final-score rule. Bump `version` on every change. |
| `cv_rubric.json` | The 6 CV criteria: weights, band descriptions, notes. Bump its `version` too. |
| `interview_rubric.json` | The 4 interview dimensions: weights, band descriptions, keywords. |

Rules (enforced by the backend at load time and in CI):
1. Component weights sum to **1.0**, and criterion weights inside each component sum to **1.0**.
2. Every criterion uses exactly the bands `0-20`, `21-50`, `51-80`, `81-100`.
3. A criterion may only use its own component's evidence (`cv` criteria use CV evidence, `interview` criteria use interview evidence).
4. Excluded attributes can never be criteria and can never be removed: university prestige, GPA, hobbies, accent, inferred personality, emotional appearance, natural-language fluency, age, city.
5. Criterion ids are unique across components.

Validate: `cd backend && python -m app.modules.scoring_engine ../rubrics/scoring_model.json`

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

## Changing weights from the application
An `ie_admin` user can change component and criterion weights with `PUT /api/v1/rubrics/active` (a reason is required). Criteria, bands, exclusions and governance cannot be changed this way; they only change through these files and an IE-reviewed PR.
- Each change creates and activates a new version `<file version>+w<n>` (e.g. `2.0.0+w1`); old versions stay in `GET /api/v1/rubrics` and every change is in the audit log.
- Evaluations keep the version they were scored with.
- Restarting the server keeps the latest weights. Bumping `version` in `scoring_model.json` releases a new baseline that replaces them.
- When a weight change should become the new baseline, copy it into these files and bump `version`.

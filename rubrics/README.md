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

## Open questions for the IE team
- **Missing experience or certificates sections.** The rule "not verified is never counted as zero; no final score while a criterion is not verified" means a junior candidate whose CV has no experience (or certificates) section gets no final score unless the reviewer rates the criterion after asking in the interview. With the draft v2 answer keys, 5 of the 12 interviewed candidates and 20 of 40 CVs are affected (`backend/evaluation/reports/sensitivity_oat_reference.md`, treatment A vs B). Options: (1) keep the rule, so the reviewer confirms "no experience" in the interview and rates 0-20; (2) make experience/certificates optional (`required` per criterion) and renormalise the CV weights when they are not verified; (3) another rule. Please decide.

## Changing weights from the application
An `ie_admin` user can change component and criterion weights with `PUT /api/v1/rubrics/active` (a reason is required). Criteria, bands, exclusions and governance cannot be changed this way; they only change through these files and an IE-reviewed PR.
- Each change creates and activates a new version `<file version>+w<n>` (e.g. `2.0.0+w1`); old versions stay in `GET /api/v1/rubrics` and every change is in the audit log.
- Evaluations keep the version they were scored with.
- Restarting the server keeps the latest weights. Bumping `version` in `scoring_model.json` releases a new baseline that replaces them.
- When a weight change should become the new baseline, copy it into these files and bump `version`.

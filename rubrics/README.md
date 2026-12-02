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
6. `absence_policy` (optional, CV-only criteria): `absent_score` within 0-20 and `status` `pending_ie_approval`, `team_approved` or `ie_approved`.

Validate: `cd backend && python -m app.modules.scoring_engine ../rubrics/scoring_model.json`

## Open questions for the IE team
- **Missing experience or certificates sections: absence confirmation rule (implemented; approved by the project team on 2026-12-02 with `absent_score` 0; formal IE sign-off pending).** A candidate whose CV has no experience (or certificates) section used to get no final score, because "not verified" is never counted as zero (5 of the 12 interviewed candidates and 20 of 40 CVs with the draft v2 answer keys). Rule in `cv_rubric.json` (1.1.0, status `team_approved` since 1.1.1) as `absence_policy` on `experience` and `certificates`:
  - The system never fills anything in. A reviewer who has checked the CV may mark the criterion "Not in CV"; it is then rated `absent_score` (default `0`, must be in the lowest band 0-20) instead of staying not verified.
  - Only criteria that carry an `absence_policy` allow it, and only CV-only criteria may carry one. The interview score is not affected.
  - Every confirmation is written to the audit log (`absence_confirmed`) with the reviewer, the time and the rule status. The UI shows "Rule pending IE approval" only while `status` is `pending_ie_approval`.
  - Basis: project_guide.md 2.1 rule 4 (missing data is never zero "without reviewer inspection").
  - Rejected alternative: ignoring the criterion and redistributing its weight. The 0-20 band already means "no relevant experience" / "none".
  - Effect on rank stability: `backend/evaluation/reports/sensitivity_oat_reference.md`, treatment B.
  - **IE sign-off:** confirm (set `"status": "ie_approved"`), change `absent_score`, or reject (remove `absence_policy`). Bump the versions in the same PR.
- **Turkish spellings of English keywords (added, pending your review).** Speech-to-text writes `transaction` as `transeksiyon` when it is pronounced the Turkish way (voice counterfactual, `backend/evaluation/reports/voice_swap_whisper-1.md`). `interview_rubric.json` 1.1.0 therefore lists `transaksiyon` and `transeksiyon` under `technical_accuracy`. Keywords only produce hints for the reviewer, never scores. Spaces, hyphens and case no longer matter (`veri tabanı` = `veritabanı`). Please confirm or edit the list, and add other variants you expect.

## Changing weights from the application
An `ie_admin` user can change component and criterion weights with `PUT /api/v1/rubrics/active` (a reason is required). Criteria, bands, exclusions and governance cannot be changed this way; they only change through these files and an IE-reviewed PR.
- Each change creates and activates a new version `<file version>+w<n>` (e.g. `2.0.0+w1`); old versions stay in `GET /api/v1/rubrics` and every change is in the audit log.
- Evaluations keep the version they were scored with.
- Restarting the server keeps the latest weights. Bumping `version` in `scoring_model.json` releases a new baseline that replaces them.
- When a weight change should become the new baseline, copy it into these files and bump `version`.

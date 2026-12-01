# CLAUDE.md — Rules for all Claude Code sessions

Project: Explainable AI-Assisted Recruitment Decision Support System (junior software developer roles).
Team: 4 Software Engineers (SWE) + 2 Industrial Engineers (IE). IE owns `/rubrics`; SWE owns code.

## 0. Authoritative project reference
Read [project_guide.md](project_guide.md) before any non-trivial work. It defines Phase 1 scope vs. Phase 2 deferrals, the IE decision model (weighted-sum MCDM, sensitivity and counterfactual-invariance protocol), the target database schema, the target REST contract (`/api/v1/...`, consent gating, override + audit log), team roles, and the 10-week plan.
- If this file and the guide disagree, the guide wins; flag the conflict to the team instead of silently choosing.
- Phase 0 (foundation) is done: shared ORM schema, Pydantic contracts, `/api/v1` routes, consent gating, audit log helper, rubric validation. No endpoint returns 501 any more. Files are stored under `STORAGE_PATH/candidates/<id>/{cv,interview}/` via `app/storage.py`. Auth is implemented in `app/auth.py` (dependencies `reviewer`, `ie_admin`, `any_staff`, `reader`); every write endpoint must use one of them and pass the user to `audit.record(actor=..., actor_role=...)`.
- Additional exclusion from the guide: natural-language fluency is not scored unless explicitly justified as a core job requirement.

## 0.1 Technology decisions (approved)
- LLM: **OpenAI** with Structured Outputs bound to the Pydantic contracts in `backend/app/schemas/`. No other LLM provider.
- STT: **OpenAI Whisper API**; always extract 16kHz mono `.mp3` locally with `ffmpeg` first (`interview_analyzer/audio.py` → `stt.py` → `turns.py`). Whisper has no speaker labels: turns are inferred from pauses and questions (`speaker_source: "heuristic"`), uncertain turns are flagged for the reviewer. The vocabulary prompt (`STT_VOCABULARY_PROMPT`) must stay generic, never built from rubric keywords. Any change to STT or turn detection must re-run `python -m evaluation.stt_baseline` and `python -m evaluation.voice_swap` (add `--transcribe` to both when STT settings change) and commit the reports; floors live in `tests/test_stt_pipeline.py` and `tests/test_voice_swap.py`.
- Auth: lightweight **JWT with two roles**: `hr_reviewer` and `ie_admin`. No sign-up or password-reset flows (accounts via `python -m app.users`). Rubric/weight changes are `ie_admin` only; candidate writes, scoring and overrides are `hr_reviewer` only (separation of duties); overrides need a reason. The role is always read from the database, never trusted from the token. Reads require a token too (`AUTH_REQUIRED_FOR_READS=true`, default).

## 1. Architecture rules
- Monorepo: `/frontend` (React+Vite+Tailwind), `/backend` (FastAPI+SQLAlchemy), `/rubrics`, `/sample_data`.
- Backend business logic lives ONLY in `backend/app/modules/{cv_parser,scoring_engine,interview_analyzer}`. Routers in `backend/app/api/v1/` stay thin (validation, persistence, audit).
- `backend/app/schemas/` holds the shared contracts. Every extractor/analyzer (rule-based or LLM) must return `ExtractedProfileData` / `InterviewAnalysisData`. Change a contract only in a PR that updates its producers, consumers, tests and the frontend.
- Modules are pure and independent: no module imports another module's internals; they exchange plain dicts / Pydantic models.
- Database: SQLite locally, PostgreSQL-compatible. Use SQLAlchemy 2.x only; no raw SQL dialect features. Configure via `DATABASE_URL`.
- Schema changes: edit `backend/app/models.py` and add an Alembic migration (`alembic revision --autogenerate`). Never edit an applied migration. Migrations run automatically at startup.
- The scoring model files are the source of truth: `rubrics/scoring_model.json` (components, weights, exclusions, governance) plus one rubric per component (`cv_rubric.json`, `interview_rubric.json`). Bumping the model `version` creates and activates a new `RubricConfig` row at startup (old rows are kept for audit). `PUT /rubrics/active` creates runtime versions `<version>+w<n>` (weights only); startup never re-activates a version that already exists.
- Every state change (candidate created, score computed, override, rubric change) must write an `AuditLog` row via `app/audit.py`.
- Secrets only via environment (`.env`, never committed). Never hardcode keys. Keep `.env.example` current.
- Scoring is deterministic and two-stage (project_guide.md 3.1): component score `S_ik = Σ_j w_kj · r_ikj`, final `S_i = Σ_k W_k · S_ik` (CV 0.40 + interview 0.60), `r ∈ [0,100]`, weights sum to 1 at each level. No final score until every required component is complete (CV-only pre-evaluation otherwise). A component may only use its own evidence: CV information never enters the interview score. LLMs must NEVER compute or alter any score; they may only suggest evidence and draft ratings for human confirmation.
- Weights and criteria come from `/rubrics/*.json`, never hardcoded in code.

## 2. Fairness / excluded factors
- The following are PROHIBITED as inputs, features, prompts or UI filters: university prestige, GPA, hobbies, accent, inferred personality, emotional appearance, age, city/location (and any protected characteristic or proxy: name, gender, nationality, photo). The education criterion assesses relevant field and coursework only.
- `scoring_engine` rejects excluded criteria; keep and extend tests for this. Do not remove safeguards.
- Communication scoring covers clarity of technical content only.
- Every rubric criterion uses exactly four bands: 0-20, 21-50, 51-80, 81-100 (enforced by `app/schemas/rubric.py`).

## 3. Explainability & evidence linking
- Every extracted fact or rating must carry evidence: CV → exact `source_snippet` + `char_start/char_end`; interview → `timestamp_start/timestamp_end` (seconds) + verbatim `evidence_quote`.
- Every CV extractor's output must pass `cv_parser.verify_snippets()` against the raw CV text; ungrounded items are rejected or marked `not_verified`.
- Never paraphrase in place of the source quote; paraphrase may be added alongside.
- Missing data is `"not_verified"` — NEVER treated as absence or zero by the system. Scores with unverified criteria are flagged `complete: false`. Only exception: a reviewer may explicitly confirm a CV section as absent (`"confirmed_absent"`) on criteria whose rubric entry has an `absence_policy` (project_guide.md 2.1 rule 4, "without reviewer inspection"); the engine then uses the rubric's `absent_score` and the confirmation is audit-logged.
- Every score response includes per-criterion breakdown (weight, rating, contribution) and rubric version.
- Uncertain AI output must carry an `uncertainty` flag with reasons.

## 4. Human-in-the-loop safeguards
- The system is decision SUPPORT only. No auto-reject, auto-shortlist, ranking-to-decision, or candidate notification features.
- API responses include `decision_support_only: true`. UI must show that reviewers make final decisions.
- AI-generated comments are drafts: `requires_human_review: true` until a reviewer confirms/edits.
- Reviewer overrides must be possible and (when implemented) audit-logged with user, time, reason.

## 5. API conventions
- All routes live under `/api/v1` (contract: project_guide.md section 5). JSON, snake_case fields, REST nouns.
- Validate with Pydantic; invalid input → 422 with a clear message; missing resource → 404; duplicate → 409; not yet built → 501.
- Candidate records require `consent_verified: true`. Candidates are identified by `anonymized_code` (e.g. `CAND-001`); never store or show names in API models.
- Frontend calls the backend through the Vite `/api` proxy (`frontend/src/api.js`); no hardcoded hosts.
- Breaking API changes require updating README and frontend in the same PR.

## 6. Privacy
- Candidate files/recordings go under `STORAGE_PATH` (gitignored). Only synthetic data in `/sample_data`. Never commit real PII.
- Do not send candidate PII to external services without explicit team approval.
- Erasure (KVKK): `DELETE /api/v1/candidates/{id}` removes every stored file and all candidate content (CV text, profile, interview analysis, evaluations) and keeps a tombstone plus the audit log. Any new table or file that holds candidate data must be removed there too (extend `tests/test_candidate_erasure.py`). Audit rows must never contain CV or interview content.

## 7. Workflow
- English for code, comments, commits, docs. Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`).
- Branches: `feat/frontend-ui`, `feat/cv-extraction`, `feat/interview-analysis`, `feat/scoring-rubric`; merge to `main` via PR with ≥1 review (IE review for rubric changes).
- Run before committing: `cd backend && pytest` and `cd frontend && npm run build`.
- Add/adjust tests for any module change.
- LLM CV extractor (`cv_parser/llm_extractor.py`): the model returns verbatim quotes only, never offsets or scores; code locates every quote in the raw text and rejects what it cannot find. Only the output of `minimise()` (contact data, age, GPA and injected instructions masked) may be sent to the API. Bump `PROMPT_VERSION` whenever the prompt or schema changes, then refresh the cache with `python -m evaluation.cv_compare --call-api` and commit `evaluation/cache/cv_llm/` plus the reports; floors live in `tests/test_cv_llm.py`.
- Any change to a CV extractor must re-run `python -m evaluation.cv_baseline` and commit the regenerated report in `backend/evaluation/reports/`. Never lower the floors in `tests/test_ie_dataset.py`; raise them when results improve. Do not tune an extractor to a single answer key: if an answer key looks inconsistent, report it to the IE team. IE dataset v2 answer keys are drafts (`status: draft_pending_ie_review`); add accuracy floors for v2 only after the IE team sets `ie_approved`.

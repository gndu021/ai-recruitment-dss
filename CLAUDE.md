# CLAUDE.md — Rules for all Claude Code sessions

Project: Explainable AI-Assisted Recruitment Decision Support System (junior software developer roles).
Team: 4 Software Engineers (SWE) + 2 Industrial Engineers (IE). IE owns `/rubrics`; SWE owns code.

## 0. Authoritative project reference
Read [project_guide.md](project_guide.md) before any non-trivial work. It defines Phase 1 scope vs. Phase 2 deferrals, the IE decision model (weighted-sum MCDM, sensitivity and counterfactual-invariance protocol), the target database schema, the target REST contract (`/api/v1/...`, consent gating, override + audit log), team roles, and the 10-week plan.
- If this file and the guide disagree, the guide wins; flag the conflict to the team instead of silently choosing.
- The current baseline code is a skeleton and does not yet implement the full guide (e.g. unversioned endpoints, no auth/RBAC, no consent flag, no audit log, no override endpoint). Build toward the guide.
- Additional exclusion from the guide: natural-language fluency is not scored unless explicitly justified as a core job requirement.

## 1. Architecture rules
- Monorepo: `/frontend` (React+Vite+Tailwind), `/backend` (FastAPI+SQLAlchemy), `/rubrics`, `/sample_data`.
- Backend business logic lives ONLY in `backend/app/modules/{cv_parser,scoring_engine,interview_analyzer}`. `main.py` stays thin (routing/validation).
- Modules are pure and independent: no module imports another module's internals; they exchange plain dicts / Pydantic models.
- Database: SQLite locally, PostgreSQL-compatible. Use SQLAlchemy 2.x only; no raw SQL dialect features. Configure via `DATABASE_URL`.
- Secrets only via environment (`.env`, never committed). Never hardcode keys. Keep `.env.example` current.
- Scoring is deterministic: `S_i = Σ w_j · r_ij`, `r_ij ∈ [0,100]`, `Σ w_j = 1`. LLMs must NEVER compute or alter the final score; they may only suggest evidence and draft ratings for human confirmation.
- Weights and criteria come from `/rubrics/*.json`, never hardcoded in code.

## 2. Fairness / excluded factors
- The following are PROHIBITED as inputs, features, prompts or UI filters: university prestige, hobbies, accent, inferred personality, emotional appearance (and any protected characteristic or proxy: name, gender, age, nationality, photo).
- `scoring_engine` rejects excluded criteria; keep and extend tests for this. Do not remove safeguards.
- Communication scoring covers clarity of technical content only.

## 3. Explainability & evidence linking
- Every extracted fact or rating must carry evidence: CV → exact `source_snippet` + `char_start/char_end`; interview → `timestamp` + verbatim `evidence_quote`.
- Never paraphrase in place of the source quote; paraphrase may be added alongside.
- Missing data is `"not_verified"` — NEVER treated as absence or zero. Scores with unverified criteria are flagged `complete: false`.
- Every score response includes per-criterion breakdown (weight, rating, contribution) and rubric version.
- Uncertain AI output must carry an `uncertainty` flag with reasons.

## 4. Human-in-the-loop safeguards
- The system is decision SUPPORT only. No auto-reject, auto-shortlist, ranking-to-decision, or candidate notification features.
- API responses include `decision_support_only: true`. UI must show that reviewers make final decisions.
- AI-generated comments are drafts: `requires_human_review: true` until a reviewer confirms/edits.
- Reviewer overrides must be possible and (when implemented) audit-logged with user, time, reason.

## 5. API conventions
- JSON, snake_case fields, REST nouns (`/candidates`, `/rubric`, `/score`); `/health` for liveness.
- Validate with Pydantic; invalid input → HTTP 422 with a clear message; missing resource → 404.
- Frontend calls backend via `/api` proxy (Vite) — no hardcoded hosts.
- Breaking API changes require updating README and frontend in the same PR.

## 6. Privacy
- Candidate files/recordings go under `STORAGE_PATH` (gitignored). Only synthetic data in `/sample_data`. Never commit real PII.
- Do not send candidate PII to external services without explicit team approval.

## 7. Workflow
- English for code, comments, commits, docs. Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`).
- Branches: `feat/frontend-ui`, `feat/cv-extraction`, `feat/interview-analysis`, `feat/scoring-rubric`; merge to `main` via PR with ≥1 review (IE review for rubric changes).
- Run before committing: `cd backend && pytest` and `cd frontend && npm run build`.
- Add/adjust tests for any module change.

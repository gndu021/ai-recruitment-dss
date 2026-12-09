# Explainable AI-Assisted Recruitment Decision Support System

Decision-support tool for screening **junior software developer** candidates. It extracts evidence from CVs and interviews, scores candidates with a transparent weighted-sum rubric, and links every claim to its source. **Humans make all hiring decisions.**

**User manual (with screenshots):** [docs/user_manual.md](docs/user_manual.md)

## Structure
| Path | Purpose |
|---|---|
| `frontend/` | React + Vite + Tailwind; login, TR/EN, role-based screens (design tokens in `tailwind.config.js`) |
| `backend/` | FastAPI + SQLAlchemy API |
| `backend/app/modules/cv_parser` | PDF/TXT → column-aware text → skills/projects/education/experience/certificates (English + Turkish) with source snippets; missing data = "not verified"; GPA, age, institution never extracted |
| `backend/app/modules/scoring_engine` | Deterministic two-stage weighted sum (CV 40% + interview 60%) |
| `backend/app/modules/interview_analyzer` | Recording → ffmpeg (16 kHz mono) → Whisper → speaker turns → evidence-linked comments with uncertainty flags |
| `rubrics/` | Editable rubric/weights (IE team) |
| `sample_data/` | Synthetic CVs and interview transcript (demo seed) |
| `sample_data/ie_dataset_v1/` | IE team's 40 synthetic CVs (PDF + TXT) with answer keys (test set) |
| `sample_data/ie_dataset_v2/` | IE team's 40 Turkish CVs, 12 matched interviews with synthetic recordings and ground-truth timing (end-to-end set) |
| `backend/evaluation/` | Offline evaluation of extractors against the answer keys; reports in `reports/` |

## Prerequisites
Python 3.11+, Node 18+, Git, `ffmpeg` (interview pipeline). Optional: GitHub CLI `gh`.

## Setup
```bash
git clone <repo-url> && cd ai-recruitment-dss
cp .env.example .env        # OpenAI key needed only for LLM/Whisper features

# Backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest                      # should pass
uvicorn app.main:app --reload --port 8000

# Frontend (new terminal)
cd frontend
npm install
npm run dev                 # http://localhost:5173
```
API docs: http://localhost:8000/docs · Validate the scoring model: `python -m app.modules.scoring_engine ../rubrics/scoring_model.json`

## Accounts and roles
Two roles, no sign-up or password-reset screens (accounts are created by an administrator):

| Role | Can |
|---|---|
| `hr_reviewer` | create candidates, upload CVs and interviews, score, override criterion scores (reason required) |
| `ie_admin` | change scoring weights (`PUT /rubrics/active`, reason required) |

Separation of duties: whoever sets the weights cannot change individual candidates' data or scores. Both roles can read the audit log.

```bash
cd backend
python -m app.users create alice --role hr_reviewer --full-name "Alice"   # asks for a password
python -m app.users create ie1 --role ie_admin
python -m app.users list | set-password <user> | deactivate <user>
```
Log in with `POST /api/v1/auth/login` (`{"username", "password"}`) and send `Authorization: Bearer <token>`; in Swagger use **Authorize**. Set `JWT_SECRET` in `.env` (long random string). The frontend opens on a login screen; every endpoint except login requires a token (`AUTH_REQUIRED_FOR_READS=true`, default). Create at least one `hr_reviewer` and one `ie_admin` account before first use.

## API (`/api/v1`, see `project_guide.md` section 5)
🔓 any logged-in user · 👤 `hr_reviewer` · 🛠 `ie_admin` · 👥 either role

| Method | Path | Status |
|---|---|---|
| GET | `/health` | ✅ includes DB check |
| POST | `/auth/login` · GET `/auth/me` | ✅ JWT login, current user |
| GET | `/rubrics/active` · `/rubrics` | ✅ 🔓 active model, version history |
| PUT | `/rubrics/active` | ✅ 🛠 change component/criterion weights; creates version `<file version>+w<n>`, audit-logged with reason |
| GET | `/audit-logs` · `/audit-logs/actors` | ✅ 👥 filter by `entity_type`, `entity_id`, `action`, `actor`, `date_from`, `date_to`; rows about a candidate carry its code |
| GET / POST | `/candidates` | ✅ 🔓 / 👤 POST requires `consent_verified: true` |
| GET | `/candidates/{id}` · `/candidates/{id}/evaluation` | ✅ |
| POST | `/candidates/{id}/parse-cv` | ✅ 👤 multipart: `file` (PDF/TXT) **or** `cv_text`; optional `extractor` (`rule_based` | `llm`, default `CV_EXTRACTOR`); local column-aware text extraction → extractor → snippet verification. The LLM only receives a minimised copy (e-mail, phone, URLs, age, GPA and injected instructions masked) and falls back to rule-based if the API is unavailable |
| POST | `/candidates/{id}/analyze-interview` | ✅ 👤 multipart: `file` (audio/video) **or** `transcript_text`; ffmpeg → Whisper → speaker turns → observations (≈30-60 s per recording, needs `OPENAI_API_KEY`) |
| GET | `/candidates/{id}/history` | ✅ 🔓 audit rows about one candidate (record, CV, interview, scores, overrides) |
| GET | `/candidates/{id}/interview-media` | ✅ stored recording for playback (supports range requests) |
| POST | `/candidates/{id}/score` | ✅ 👤 persists breakdown + audit log. A rating may be `"confirmed_absent"` where the rubric has an `absence_policy` (reviewer checked the CV: section not there; scored with the rubric's `absent_score`, audit action `absence_confirmed`) |
| PATCH | `/candidates/{id}/override` | ✅ 👤 change one criterion score (or set it to not verified, or `"confirmed_absent"` where allowed) with a reason; scores recomputed, previous value + reviewer stored |
| DELETE | `/candidates/{id}` | ✅ 👤 KVKK erasure (irreversible). Body `{anonymized_code, reason}` (code typed again to confirm, reason ≥ 15 chars). Deletes stored files, CV text, profile, interview analysis and evaluations; the candidate stays as a read-only tombstone (`status: erased`) so the code is never reused and the audit log stays linked. Later writes return 410 |
| GET / POST | `/trial/sessions`, `/trial/sessions/{id}`, `…/start`, `…/submit` | ✅ 👤 reviewer study: own sessions only; unassisted view without extracted evidence; timing start → submit |
| POST | `/scoring/simulate` | ✅ stateless what-if for weight sliders |
| POST | `/scoring/sensitivity` | ✅ 🛠 re-run stored evaluations of the active model with candidate weights (old/new final and rank); nothing stored |

## Database & migrations
Schema: `backend/app/models.py`; shared Pydantic contracts: `backend/app/schemas/`. Migrations (Alembic) run automatically at startup. After changing models:
```bash
cd backend && alembic revision --autogenerate -m "describe change"
```
If your local DB predates a migration, delete `backend/recruitment_dss.db` and restart.

## Evaluation (IE dataset)
```bash
cd backend && python -m evaluation.cv_baseline   # writes evaluation/reports/cv_baseline_<extractor>.md|.json
```
Measures section/field status accuracy, skill evidence recall, unsupported skills, warning precision/recall, grounding and fairness invariance (bias pairs). `pytest` enforces minimum scores, so a regression fails CI.

```bash
cd backend && python -m evaluation.stt_baseline                # offline, uses cached Whisper responses
cd backend && python -m evaluation.stt_baseline --transcribe   # re-run ffmpeg + Whisper (needs OPENAI_API_KEY)
```
Compares Whisper + speaker-turn detection on the 12 v2 recordings with the exact ground-truth timing: word error rate, speaker attribution, speaker-change precision/recall and turn start error. Report: `evaluation/reports/stt_baseline_whisper-1.md`.

```bash
cd backend && python -m evaluation.voice_swap                  # voice counterfactual (offline, cached)
cd backend && python -m evaluation.voice_swap --transcribe     # re-send swapped + original recordings to Whisper
```
Same 12 interviews with the interviewer and candidate voices swapped (`interviews/voice_swap/`). Compares per-speaker word error rate, speaker attribution, review flags and rubric keyword evidence; the original recordings are transcribed twice as a noise control. Report: `evaluation/reports/voice_swap_whisper-1.md`.

```bash
cd backend && python -m evaluation.cv_compare                  # rule-based vs LLM on both datasets (offline, cached)
cd backend && python -m evaluation.cv_compare --call-api       # fill LLM cache misses (needs OPENAI_API_KEY)
```
Report: `evaluation/reports/cv_extractor_comparison.md` (v1 accuracy against answer keys; v2 accuracy against the **draft** answer keys awaiting IE review, coverage, grounding, rejected LLM items and disagreements). A single extractor on v2: `python -m evaluation.cv_baseline --dataset ../sample_data/ie_dataset_v2 [--extractor llm]`.

```bash
cd backend && python -m evaluation.sensitivity_oat               # OAT ±10/±20 % weight sensitivity (reference profiles)
cd backend && python -m evaluation.sensitivity_oat --source db   # same on reviewer-confirmed scores in the database
```
Rank stability (Kendall τ, Spearman ρ, pairs whose order flips, largest score change) for every component and criterion weight (project_guide.md 3.4). Report: `evaluation/reports/sensitivity_oat_<source>.md`.

### Reviewer study (R9 review time, R10 agreement)
Protocol, consent form and questionnaires: [`docs/trial/`](docs/trial/protocol.md). Participants are `hr_reviewer` accounts named by code (`p01` …); they work in the **Study** screen, where the unassisted condition receives only the raw CV text and the recording from the server. Trial ratings are stored in `trial_sessions` and never change a candidate's real evaluation.
```bash
cd backend
python -m app.trial load-candidates --ids CV-001 CV-011 CV-031 CV-036   # synthetic IE v2 candidates, cached Whisper, no API cost
python -m app.trial plan --participants p01 p02 p03 p04 --candidates CAND-9001 CAND-9011 CAND-9031 CAND-9036
python -m app.trial status
python -m evaluation.trial_analysis --questionnaire ../docs/trial/questionnaire.csv   # after the study
```

```bash
cd backend && python -m evaluation.explainability_report               # evidence linking + reliability (offline)
cd backend && python -m evaluation.explainability_report --source db   # adds reviewer overrides from the database
```
project_guide.md 7.2 items 4 and 6. Checks that every CV item, warning, interview observation and score row links to its source (CV quote at its exact position, interview quote verbatim at a timestamp that lands on the quoted turn), and counts not-verified flags, uncertainty flags and override rates. Report: `evaluation/reports/explainability_reliability_<source>.md`. Re-run after changing an extractor, the analyzer or STT.

## For Industrial Engineers
The scoring model is two-stage: **final = CV 40% + technical interview 60%** (see `project_guide.md` 3.1-3.2).
- `rubrics/scoring_model.json`: component weights, excluded attributes, governance.
- `rubrics/cv_rubric.json` (6 criteria) and `rubrics/interview_rubric.json` (4 dimensions).

Weights must sum to 1.0 at each level; every criterion uses the four bands 0-20 / 21-50 / 51-80 / 81-100; excluded attributes (university prestige, GPA, hobbies, accent, inferred personality, emotional appearance, age, city, fluency) can never become criteria. See `rubrics/README.md`.

## Branches
`main` (stable) · `feat/frontend-ui` · `feat/cv-extraction` · `feat/interview-analysis` · `feat/scoring-rubric`. Open PRs into `main`. Read `CLAUDE.md` before using Claude Code.

## PostgreSQL
Set `DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/dbname` and `pip install "psycopg[binary]"`.

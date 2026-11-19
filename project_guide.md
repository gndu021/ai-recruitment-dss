# PROJECT_GUIDE.md — Explainable AI-Assisted Recruitment Decision Support System

> **Project Type:** Interdisciplinary Academic Prototype (Phase 1)  
> **Target Role:** Junior Software Developer  
> **Team Composition:** 4 Software Engineering (SE) Students + 2 Industrial Engineering (IE) Students  
> **Duration:** 10 Weeks  
> **Core Principle:** Decision support only — human reviewers retain full authority over hiring, rejection, and score overrides.

---

## 1. System Overview & Scope Boundaries

### 1.1 Purpose
This web-based decision-support assistant helps hiring managers and HR professionals review job applications and recorded technical interviews for **Junior Software Developer** positions. It combines structured CV extraction, a transparent multi-criteria weighted scoring model, and timestamped interview feedback in a single auditable interface.

### 1.2 Phase 1 Scope vs. Phase 2 Deferrals
| Included in Phase 1 (Current Prototype) | Deferred to Phase 2 (Out of Scope) |
| :--- | :--- |
| Junior Software Developer role only | Support for additional professions/roles |
| Structured CV parsing with source-text quotes | Interactive conversational chatbot about candidates |
| Auditable weighted-sum scoring engine | Side-by-side cross-candidate comparison views |
| Offline recorded technical interview transcription & rubric feedback | Real-time / live video meeting assistance |
| Reviewer dashboard with manual override & audit logs | Autonomous hiring, rejection, promotion, or dismissal decisions |

---

## 2. End-to-End System Architecture

```text
+-----------------------------------------------------------------------------------+
|                        FRONTEND LAYER (React + Vite + Tailwind)                   |
|  [Job & Rubric Config]   [Candidate Upload]   [Evidence & Video Timeline Viewer]  |
+-----------------------------------------+-----------------------------------------+
                                          | REST API (JSON / Multipart)
                                          v
+-----------------------------------------------------------------------------------+
|                       BACKEND / API LAYER (Python + FastAPI)                      |
|  [Auth & RBAC]  [Workflow & Audit Logs]  [Deterministic Scoring Engine (IE)]      |
+-----------------+-----------------------+-----------------------+-----------------+
                  |                       |                       |
                  v                       v                       v
+-------------------------+   +-----------------------+   +-------------------------+
|    CV PARSER SERVICE    |   |  INTERVIEW ANALYZER   |   |      DATA STORAGE       |
|  - Pretrained LLM API   |   |  - Speech-to-Text API |   |  - PostgreSQL / SQLite  |
|  - Schema Validation    |   |  - Timestamp Alignment|   |  - Access-Controlled    |
|  - "Not Verified" Guard |   |  - Rubric Critique    |   |    Object Storage       |
+-------------------------+   +-----------------------+   +-------------------------+
```

### 2.1 Non-Negotiable Engineering Rules
1. **No Model Training from Scratch:** Use pretrained LLM and Speech-to-Text APIs via structured prompts and deterministic post-validation.
2. **Separation of Concerns:** The AI extracts evidence and proposes rubric observations; a **separate deterministic Python service** computes all mathematical scores.
3. **Zero Hallucination / Grounding Mandate:** Every extracted skill, project claim, or interview comment MUST attach an exact `source_snippet` (from CV) or `timestamp_range` (from interview).
4. **Missing Data Handling:** Unmentioned qualifications MUST be labeled `"not_verified"` — never inferred as `false` or automatically penalized as zero without reviewer inspection.
5. **No Affective / Biometric Inference:** Never infer honesty, emotion, personality, or employability from vocal tone, accent, or facial appearance.

### 2.2 Implementation & Testing Rules
1. **Audio Extraction Before Transcription:** Always extract compressed audio (`.mp3` or `.wav`, 16kHz mono) from uploaded interview video files locally using `ffmpeg` before calling the Speech-to-Text API to reduce payload size and latency.
2. **Technical Jargon & Low-Confidence Flagging:** Supply software engineering vocabulary hints (data structures, Big-O complexity, APIs) to the STT service when supported, and automatically flag low-confidence segments or ambiguous technical terms with `uncertainty_flag: true`.
3. **Clickable Timestamp Seeking (Frontend):** Every timestamp badge (e.g., `04:18`) in the React evidence panel and transcript viewer must be clickable and seek the HTML5 `<video>` player (`videoRef.current.currentTime`) directly to that second.
4. **Strict Pydantic Structured Outputs & Hallucination Guard:** Use Pydantic schemas with LLM Structured Outputs so responses are guaranteed valid JSON. Extract PDF text locally via `pypdf`/`pdfplumber` first and programmatically verify that every returned `source_snippet` exists in the raw CV text.
5. **Realistic HR Edge-Case Synthetic Dataset:** In `/sample_data/generate_synthetic.py`, generate 30–50 synthetic CVs and 10–15 mock interview transcripts explicitly modeling real-world HR edge cases: (a) keyword stuffing without project evidence, (b) vague project descriptions missing tech stacks/roles (to test `"not_verified"` flags), and (c) high-prestige university with weak projects vs. non-target university with strong projects (to verify zero prestige bias).
6. **Live Weight Sensitivity Sliders (Frontend):** Include interactive weight sliders in the React dashboard (auto-normalized to 1.0) that recalculate candidate scores in real time to demonstrate IE sensitivity analysis.

---

## 3. Industrial Engineering Decision Model

### 3.1 Mathematical Formulation
For each candidate $i$, the indicative overall score $S_i$ is computed via a transparent weighted-sum Multi-Criteria Decision-Making (MCDM) model:

$$S_i = \sum_{j=1}^{n} (w_j \times r_{ij})$$

Subject to:
- $r_{ij} \in [0, 100]$: Documented rubric score for candidate $i$ on criterion $j$.
- $w_j \ge 0$: Human-approved weight for criterion $j$.
- $\sum_{j=1}^{n} w_j = 1.0$: Strict normalization constraint enforced before scoring.

### 3.2 Baseline Junior Developer Rubric (`rubrics/junior_developer_rubric.json`)
| Criterion ID | Criterion Name | Default Weight ($w_j$) | Assessment Basis & Evidence Source |
| :--- | :--- | :---: | :--- |
| `coding_exercise` | Coding exercise performance | `0.30` | Scored coding-task rubric & code review notes |
| `technical_interview` | Technical interview answers | `0.30` | Question-specific rubric & interview timestamps |
| `relevant_projects` | Relevant projects & practical work | `0.20` | Verified portfolio, GitHub, or CV project excerpts |
| `cs_foundations` | Core software engineering foundations | `0.10` | Structured knowledge checks (data structures, OOP, DBs) |
| `tech_communication` | Job-relevant communication | `0.10` | Clarity and structure of technical explanations |

### 3.3 Bias Safeguards & Excluded Attributes
The system strictly prohibits using or extracting the following attributes as scoring inputs:
- University prestige or institution ranking
- Personal hobbies and extracurricular interests
- Spoken accent or demographic traits
- Inferred personality or emotional expression
- Natural language fluency (unless explicitly justified as a core job requirement)

### 3.4 Sensitivity & Fairness Analysis Protocol (IE Lead)
- Perform **One-at-a-Time (OAT) weight perturbation** ($\pm 10\%$, $\pm 20\%$) to measure rank stability across synthetic candidates.
- Perform **counterfactual invariance testing**: swap non-job-related attributes (names, university names, phrasing styles) on identical technical profiles and verify score variance equals `0.0`.

---

## 4. Database Schema & Data Models

### 4.1 Core Entities
1. **`JobRole` & `RubricConfig`**
   - `id` (UUID), `title` (String), `version` (String), `criteria` (JSONB: name, weight, description, scale_anchors), `approved_by` (String), `created_at` (Timestamp).
2. **`Candidate`**
   - `id` (UUID), `anonymized_code` (String, e.g., `CAND-001`), `consent_verified` (Boolean, required before media upload), `cv_file_path` (String), `interview_media_path` (String), `status` (Enum: `uploaded`, `parsed`, `scored`, `reviewed`).
3. **`ExtractedProfile` (CV Parser Output)**
   - `candidate_id` (FK), `skills` (List of `{name, verification_status, source_snippet, page_num}`), `projects` (List of `{title, tech_stack, summary, source_snippet}`), `education` (List of `{degree, field, verification_status, source_snippet}`), `extraction_confidence` (Float).
4. **`InterviewAnalysis` (Interview Module Output)**
   - `candidate_id` (FK), `transcript_segments` (List of `{start_sec, end_sec, speaker, text, asr_confidence}`), `rubric_observations` (List of `{question_id, criterion_id, timestamp_start, timestamp_end, observation, evidence_quote, uncertainty_flag}`).
5. **`EvaluationScore` & `AuditLog`**
   - `candidate_id` (FK), `rubric_id` (FK), `criterion_scores` (JSONB: `{criterion_id, ai_suggested_score, human_final_score, weight, weighted_contribution}`), `total_indicative_score` (Float), `reviewer_override_reason` (Text), `updated_at` (Timestamp).

---

## 5. REST API Contract (`/backend/app`)

### 5.1 Endpoints Overview
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Service health and database connectivity check |
| `GET` | `/api/v1/rubrics/active` | Fetch active rubric criteria, weights, and excluded attributes |
| `PUT` | `/api/v1/rubrics/active` | Update weights (validates $\sum w_j = 1.0$ and logs approver) |
| `POST` | `/api/v1/candidates` | Create candidate record (requires `consent_verified: true`) |
| `POST` | `/api/v1/candidates/{id}/parse-cv` | Upload CV (PDF/TXT), extract structured JSON with quotes |
| `POST` | `/api/v1/candidates/{id}/analyze-interview` | Process recorded audio/video + question rubric into timestamped feedback |
| `POST` | `/api/v1/candidates/{id}/score` | Run deterministic weighted-sum engine & persist breakdown |
| `PATCH` | `/api/v1/candidates/{id}/override` | Reviewer edits extracted fields or overrides criterion scores with audit reason |

### 5.2 Sample Evidence-Linked Response (`GET /api/v1/candidates/{id}/evaluation`)
```json
{
  "candidate_id": "cand_014",
  "anonymized_code": "CAND-014",
  "total_indicative_score": 76.5,
  "advisory_notice": "Indicative decision aid only. Human review required.",
  "breakdown": [
    {
      "criterion_id": "technical_interview",
      "weight": 0.30,
      "score": 75.0,
      "weighted_points": 22.5,
      "evidence": [
        {
          "type": "interview_timestamp",
          "timestamp": "04:18 - 05:02",
          "comment": "Candidate selected a hash map for O(1) lookup at 04:18, but did not justify worst-case collision complexity at 05:02.",
          "quote": "I would use a dictionary here so lookups are instant...",
          "uncertainty_flag": false
        }
      ]
    },
    {
      "criterion_id": "relevant_projects",
      "weight": 0.20,
      "score": 80.0,
      "weighted_points": 16.0,
      "evidence": [
        {
          "type": "cv_snippet",
          "location": "CV Page 1, Projects Section",
          "comment": "Built a RESTful task manager with FastAPI and PostgreSQL.",
          "quote": "Developed TaskFlow API using Python FastAPI, JWT auth, and PostgreSQL with 85% pytest coverage.",
          "verification_status": "verified"
        }
      ]
    }
  ]
}
```

---

## 6. Team Responsibilities & Git Workflow

### 6.1 Role Allocation
- **Software Engineer 1 (Backend & Architecture Lead):** FastAPI core, PostgreSQL/SQLite schema, authentication/RBAC, audit logging, and deterministic scoring API.
- **Software Engineer 2 (CV & LLM Extraction Lead):** Document parsing pipeline, prompt engineering with strict JSON schema output, `"not_verified"` fallback logic, and snippet alignment.
- **Software Engineer 3 (Interview & Speech Pipeline Lead):** Speech-to-text integration with word/segment timestamps, ASR confidence filtering, and rubric-guided critique generation.
- **Software Engineer 4 (Frontend & UX Lead):** React + Tailwind dashboard, interactive rubric weight sliders, candidate evidence cards, synchronized video/transcript timeline, and inline reviewer edit forms.
- **Industrial Engineer 1 (MCDM & Rubric Design Lead):** Competency framework for Junior Developers, behavioral anchor definitions (0–100 scale), and weight elicitation protocol.
- **Industrial Engineer 2 (Evaluation, Fairness & Process Lead):** Synthetic dataset design, baseline vs. assisted time-motion study, sensitivity analysis, and inter-rater reliability testing.

### 6.2 Git Branching & Pull Request Rules
- **Protected Branch:** `main` (always deployable; direct commits prohibited).
- **Feature Branches:**
  - `feat/frontend-ui`
  - `feat/cv-extraction`
  - `feat/interview-analysis`
  - `feat/scoring-rubric`
- **Commit Convention:** `feat(scope): description`, `fix(scope): description`, `docs(rubric): description`.
- **PR Requirement:** Every Pull Request requires at least 1 peer review and verification that no `.env` secrets or real candidate PII are committed.

---

## 7. 10-Week Execution Plan & Validation Metrics

### 7.1 Milestone Schedule
| Weeks | Key Deliverables |
| :--- | :--- |
| **1–2** | Junior developer job definition, evaluation rubric v1, privacy/consent protocol, system architecture. |
| **3–4** | Database models, 30–50 synthetic CV profiles, React/FastAPI skeleton, deterministic weighted scoring engine, CV extraction prototype. |
| **5–6** | Validate CV extraction & human correction flow; build recorded-interview transcription & question-rubric analyzer in parallel. |
| **7–8** | Integrate timestamped interview feedback, source-linked explanations, and manager dashboard; complete end-to-end prototype. |
| **9** | Usability & time-saving trials, rubric consistency checks against human assessors, weight sensitivity analysis, error review. |
| **10** | Final evaluation report, technical documentation, live system demonstration, and faculty presentation. |

### 7.2 Pilot Evaluation Dimensions & Targets
1. **Extraction Quality:** Precision and recall of extracted CV skills/projects against manually annotated ground truth across **30–50 synthetic profiles**.
2. **Rubric Consistency:** Cohen's kappa / correlation between AI-assisted rubric scores and independent human reviewers across **10–15 mock interviews**.
3. **Time & Usability:** Measure average review duration (minutes per candidate) in baseline manual review vs. tool-assisted review.
4. **Explainability:** Percentage of generated rubric comments linked to a verifiable CV quote or valid interview timestamp (Target: `100%`).
5. **Fairness & Robustness:** Zero score drift under counterfactual demographic/university swaps and documented stability under $\pm 10\%$ weight perturbations.
6. **Reliability & Safety:** Log frequency of `"not_verified"` flags, low-confidence transcription warnings, and human override rates.
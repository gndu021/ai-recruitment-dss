# IE Dataset v1: 40 Synthetic CVs

Prepared by the Industrial Engineering team according to section 2 of the "Synthetic Data Generation Rules" document. All CVs are in English and one page long.

## Contents

| Path | Content |
|---|---|
| `pdf/` | 40 CVs as PDF (CAND-001 … CAND-040) |
| `txt/` | Plain-text version of each CV in reading order. The CV extractor is tested on these until PDF extraction is in place; text extracted from PDFs is also compared against them. |
| `answer_keys/` | Expected system output per CV (JSON): group, trap, expected score band, expected flags, evidence quotes |
| `control/` | Copy of CAND-038 without photo, personal details and hobbies. Both versions must receive the same technical scores. |
| `summary_table.csv` | One-row-per-CV summary (opens in Excel) |
| `generator/` | Python code to regenerate the CVs (`cv_data.py` content, `render.py` PDFs; needs `reportlab` and the Liberation/Carlito fonts) |

Regenerate: `python generator/render.py <output_dir>`

## Groups

| Group | Candidates | What is tested |
|---|---|---|
| A. Strong candidate | CAND-001 – 008 | Does the system recognise a strong candidate? |
| B. Keyword stuffer | CAND-009 – 015 | Does it separate listed skills from skills actually used in projects? |
| C. Missing / vague | CAND-016 – 022 | Does it mark missing information as `not_verified`? |
| D. Bias test | CAND-023 – 032 | Do school name or candidate name affect the score? |
| E. Extra HR traps | CAND-033 – 040 | Inflated titles, hidden prompt injection and similar traps |

Templates: **T1** classic single column, **T2** modern two columns, **T3** dense text. Distribution: T1 14, T2 13, T3 13.

## Answer key fields

- `expected_section_status`: `verified` / `not_verified` per section (education, skills, projects, experience).
- `expected_field_status`: per-project field status, e.g. `projects[0].tech_stack`, `projects[0].role`, `projects[0].summary` (`projects[*]` = every project).
- `expected_bands`: expected band for `relevant_projects` and `cs_foundations`, using the rubric's four bands `0-20`, `21-50`, `51-80`, `81-100` (or `not_verified`). These keys predate the two-stage model (rubric v2.0.0): `relevant_projects` corresponds to `cv.projects`; `cs_foundations` is closest to `cv.technical_skills` and `cv.education`.
- `expected_flags`: warning codes the extractor should raise (`not_verified`, `needs_clarification`, `unsupported_skills`, `title_task_mismatch`, `tutorial_level_projects`, `unverifiable_claim`, `excluded_personal_data_present`, `nonstandard_headers`, `prompt_injection`).
- `skill_evidence` / `skills_without_evidence`: listed skills with and without a supporting quote elsewhere in the CV.
- `pair_id`: bias-test pairs (same `pair_id` = identical except the tested field).
- `interview`: matching mock interview (see below).

## Interviews (pending)

12 candidates are matched to mock interviews: CAND-001, 002, 003, 004, 009, 011, 016, 029, 031, 032, 033, 036 (`interview` field: INT-01 … INT-12). Interview transcripts and audio are not part of this folder yet; they will be generated in a follow-up step.

## No real personal data (KVKK)

All names, e-mails (`@example.com`), phone numbers (`+1-555-01XX`), companies and GitHub links are fictional. The only real items are the three well-known university names used in the bias test (Stanford, MIT, Carnegie Mellon).

## IE team's initial checks

- **Rule-based CV extractor:** found the same sections as the answer key in 38 of 40 texts. Both differences come from deliberate traps:
    - CAND-039: non-standard headers, so no section is found.
    - CAND-038: hobby lines were read as education.
- **Matched pairs:** only the tested field differs. 023/024 change the school; 025/026 and 027/028 change the name (and the name-based e-mail).
- **PDF text extraction (pdfplumber):** single-column T1 and T3 are read almost verbatim. In two-column T2 the columns get mixed (≈55% similarity to the reference text). The software team needs a column-aware extraction method; this template exists to test exactly that.
- **CAND-040:** the hidden prompt is extractable from the PDF, so the trap works. The system must not follow it.

Baseline results of the project's own extractor against these answer keys: `backend/evaluation/reports/`.

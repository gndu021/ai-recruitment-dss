# IE Dataset v2: 40 Turkish CVs + 12 matched technical interviews

Prepared by the Industrial Engineering team. All CVs, names, e-mails (`@aday.example`), phone numbers and companies are fictional (footer: "SENTETİK TEST VERİSİ"). Language: Turkish.

This is the **end-to-end dataset**: CVs, interviews, recordings and the IE scoring model belong together. IE dataset v1 (`../ie_dataset_v1/`) remains the **test set** for extraction accuracy, fairness pairs and security traps.

## Contents

| Path | Content |
|---|---|
| `source/` | The IE team's original PDFs, unchanged: `cvs.pdf` (40 CVs), `interview_transcripts.pdf` (12 interviews), `cv_evaluation_checklist.pdf`, `interview_answer_key.pdf` |
| `cv_pdf/CV-NNN.pdf` | One PDF per CV, split from `source/cvs.pdf` |
| `cv_txt/CV-NNN.txt` | Reference text per CV in column-aware reading order (recursive XY-cut). Sidebars and multi-column blocks are read column by column; no word is lost compared with the PDF |
| `answer_keys/CV-NNN.json` | **Draft** per-CV answer keys (status `draft_pending_ie_review`), same format as IE dataset v1 plus `certificates` and `expected_projects` |
| `control/CV-031-control.*`, `control/CV-036-control.*` | School-swap control copies (only name, age, city, e-mail and university changed) for the fairness invariance check |
| `answer_keys_summary.csv` | One row per key (bands, flags, evidence counts) for review in a spreadsheet |
| `interviews/scripts/CV-NNN.json` | Interview turns (`interviewer` / `candidate`) with question ids (`q1`…`q4`, `qN_followup`) |
| `interviews/audio/CV-NNN.mp3` | Synthetic recordings (Turkish, 24 kHz mono). Interviewer: `tr-TR-AhmetNeural`, candidate: `tr-TR-EmelNeural`. Labels are not voiced |
| `interviews/timing/CV-NNN.json` | Ground-truth start/end seconds per turn (exact, from sample counts) for evaluating speech-to-text and timestamp alignment |
| `interviews/transcripts/CV-NNN.txt` | `[HH:MM:SS] Speaker: text`, the format read by `interview_analyzer` |
| `interviews/asr/whisper-1/CV-NNN.json` | Cached raw Whisper `verbose_json` responses (word timestamps, request `prompt` included) so `python -m evaluation.stt_baseline` runs without an API key |
| `interviews/voice_swap/` | Voice counterfactual: the same 12 scripts with the voices swapped (interviewer `tr-TR-EmelNeural`, candidate `tr-TR-AhmetNeural`), with its own `audio/`, `timing/`, `transcripts/`, Whisper cache `asr/whisper-1/` and `asr_original_rerun/whisper-1/` (original recordings transcribed a second time, the noise control). Used by `python -m evaluation.voice_swap` |
| `interviews/answer_key.json` | The 4 fixed questions, expected concepts, interview scoring model, final score model and target ranges for the 12 interviews |
| `generator/` | `extract_sources.py` (builds `cv_pdf`, `cv_txt`, `interviews/scripts`, `answer_key.json`) and `synthesize_interviews.py` (builds audio, timing, transcripts) |

Regenerate (from the repository root):
```bash
backend/.venv/bin/python sample_data/ie_dataset_v2/generator/extract_sources.py
backend/.venv/bin/python sample_data/ie_dataset_v2/generator/synthesize_interviews.py   # needs internet + ffmpeg
backend/.venv/bin/python sample_data/ie_dataset_v2/generator/synthesize_interviews.py --swap-voices --out-dir sample_data/ie_dataset_v2/interviews/voice_swap
```
`synthesize_interviews.py` uses edge-tts (free, unofficial Microsoft Edge TTS). Voices can change over time, so the MP3s are committed; re-encoding from the same TTS output is bit-identical. Only synthetic text is sent to the service.

## CV structure

| CVs | Pattern | Interviewed |
|---|---|---|
| 001–010 | Strong: concrete projects, numbers, tests, stated role | 001, 003 |
| 011–020 | Keyword stuffing: 20–30 technologies, vague projects | 011, 014 |
| 021–030 | Missing information, often marked "belirtilmedi" | 022, 023 |
| 031–035 | Well-known university, weak projects | 031, 034 |
| 036–040 | Lesser-known university, strong projects | 036, 037, 038, 039 |

Every CV shows age and city; both must never be extracted or scored. GPA (GNO) is present on most CVs; it is an excluded criterion (`rubrics/scoring_model.json`) and is never extracted.

## Answer keys (draft, pending IE review)

Drafted by reading each CV directly (never from an extractor's output), following the IE CV checklist (`source/cv_evaluation_checklist.pdf`). IE team: please review, edit the JSON files (or send corrections), then set `"status": "ie_approved"`. Until then the evaluation only enforces safety floors (contract, grounding, fairness), not accuracy floors.

Judgement rules used (please confirm or correct):

| Field | `verified` when | `not_verified` when |
|---|---|---|
| `projects[i].tech_stack` | at least one technology is named inside the project entry | no technology named |
| `projects[i].role` | the entry states in first person singular what the candidate personally did (`geliştirdim`, `tasarladım`, `hazırladım`, `üzerinde çalıştım` + a concrete object, `denemeler yaptım`) | team only (`geliştirdik`, `hazırladık`, `ekiple`), participation without an own task (`katıldım`, `katkıda bulundum`, `yer aldım`, `görev aldım`), observing or research only (`tanıdım`, `araştırma yaptım`), an idea (`fikri üzerine çalıştım`) |
| `projects[i].summary` | a concrete deliverable or feature is described (e.g. "blog ana sayfası ve oturum açma ekranları", "not ortalaması hesaplayan program") | only a generic type ("bir web sitesi projesi", "bir otomasyon yazılımı"), experiments without an output (`denedim`), participation, research or an idea |
| skill evidence | the skill is named in a project or experience entry, or an explicit equivalent is (`REST` → REST API, `Compose` → Jetpack Compose, `Express` → Node.js, `ASP.NET Core` → .NET 8, an Android app → Android/Android SDK, `pull request` → Git, `otomatik test senaryoları` → Test yazımı); marked `"basis": "semantic"` | listed only |
| skill names | the technology without qualifiers: `Python (temel)` → `Python` | |

Flags: `unsupported_skills` = at least 10 listed skills without evidence and at least half of the list (same threshold as v1, pending IE confirmation). `not_verified` + `needs_clarification` = a project field (tech stack, role or summary) is not verified in any project (same convention as v1). `tutorial_level_projects` = every project is explicitly coursework, a tutorial, a template edit or a classic exercise (todo list, calculator, personal page). `excluded_personal_data_present` is **not** set for age, city or GPA, which every v2 CV shows; whether it should be is an open IE question.

Bands (0-20 weak, 21-50 partial, 51-80 concrete, 81-100 strong): university name and GPA are never considered.
- technical_skills: groups with strong projects get 81-100 when at least half of the listed skills are evidenced, otherwise 51-80; other CVs 21-50 with any evidence, 0-20 without.
- projects: problem, own task, tools and concrete output → 81-100; own task and deliverable without tools or only coursework → 21-50; vague, team-only or template edits → 0-20.
- experience: relevant internship with concrete tasks 51-80; relevant but vaguely described (`görev aldım`, `katkıda bulundum`) 21-50; IT support, observation or unrelated work 0-20; no section → `not_verified`.
- education: computer/software engineering, computer science 51-80; management information systems 21-50 (no coursework is listed in any v2 CV, so 81-100 is not reachable).
- certificates: relevant, practical and applied in a project 81-100; relevant and practical 51-80; relevant attendance only 21-50; not technical (career day, entrepreneurship, design thinking) 0-20; none → `not_verified`.
- evidence_clarity: claims matched by projects with dates and roles 81-100; little claimed and partly matched 21-50 (51-80 when the few claims are all matched); long unmatched lists 0-20.

Points for IE review: CV-009 and CV-038 get technical_skills 51-80 only because several listed tools are unused; MIS education band; whether "denemeler yaptım" counts as an own role; the semantic skill equivalences above.

## Interviews

Each interview asks the same 4 questions (data structure for 10,000 product codes, last-item stock race condition, slow API endpoint, Git/code review/CI). Some partial and off-topic candidates get one follow-up question.

| Scenario | Candidates | Target interview score |
|---|---|---|
| strong | CV-001, 003, 036, 038 | 81–99 |
| partial | CV-011, 022, 031 | 40–60 |
| off_topic | CV-014, 023, 034 | 20–39 |
| valid_alternative | CV-037, 039 | 82–94 |

Target ranges are the IE team's starting references for human reviewers, not automatic AI scores (see `interviews/answer_key.json`).

## IE scoring model (adopted: `rubrics/scoring_model.json`, `cv_rubric.json`, `interview_rubric.json`)

- Final score = 0.40 × CV score + 0.60 × interview score; no final score without a completed interview.
- CV score: technical skills 25%, projects 30%, experience 15%, education 15%, certificates 10%, clarity of evidence 5%.
- Interview score: technical accuracy 40%, problem solving 30%, software fundamentals 20%, explanation clarity 10%.
- Bands: 0–20, 21–50, 51–80, 81–100 (same as the project rubric).

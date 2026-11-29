# IE Dataset v2: 40 Turkish CVs + 12 matched technical interviews

Prepared by the Industrial Engineering team. All CVs, names, e-mails (`@aday.example`), phone numbers and companies are fictional (footer: "SENTETİK TEST VERİSİ"). Language: Turkish.

This is the **end-to-end dataset**: CVs, interviews, recordings and the IE scoring model belong together. IE dataset v1 (`../ie_dataset_v1/`) remains the **test set** for extraction accuracy, fairness pairs and security traps.

## Contents

| Path | Content |
|---|---|
| `source/` | The IE team's original PDFs, unchanged: `cvs.pdf` (40 CVs), `interview_transcripts.pdf` (12 interviews), `cv_evaluation_checklist.pdf`, `interview_answer_key.pdf` |
| `cv_pdf/CV-NNN.pdf` | One PDF per CV, split from `source/cvs.pdf` |
| `cv_txt/CV-NNN.txt` | Reference text per CV in column-aware reading order (recursive XY-cut). Sidebars and multi-column blocks are read column by column; no word is lost compared with the PDF |
| `interviews/scripts/CV-NNN.json` | Interview turns (`interviewer` / `candidate`) with question ids (`q1`…`q4`, `qN_followup`) |
| `interviews/audio/CV-NNN.mp3` | Synthetic recordings (Turkish, 24 kHz mono). Interviewer: `tr-TR-AhmetNeural`, candidate: `tr-TR-EmelNeural`. Labels are not voiced |
| `interviews/timing/CV-NNN.json` | Ground-truth start/end seconds per turn (exact, from sample counts) for evaluating speech-to-text and timestamp alignment |
| `interviews/transcripts/CV-NNN.txt` | `[HH:MM:SS] Speaker: text`, the format read by `interview_analyzer` |
| `interviews/asr/whisper-1/CV-NNN.json` | Cached raw Whisper `verbose_json` responses (word timestamps, request `prompt` included) so `python -m evaluation.stt_baseline` runs without an API key |
| `interviews/answer_key.json` | The 4 fixed questions, expected concepts, interview scoring model, final score model and target ranges for the 12 interviews |
| `generator/` | `extract_sources.py` (builds `cv_pdf`, `cv_txt`, `interviews/scripts`, `answer_key.json`) and `synthesize_interviews.py` (builds audio, timing, transcripts) |

Regenerate (from the repository root):
```bash
backend/.venv/bin/python sample_data/ie_dataset_v2/generator/extract_sources.py
backend/.venv/bin/python sample_data/ie_dataset_v2/generator/synthesize_interviews.py   # needs internet + ffmpeg
```
`synthesize_interviews.py` uses edge-tts (free, unofficial Microsoft Edge TTS). Voices can change over time, so the MP3s are committed; re-encoding from the same TTS output is bit-identical. Only synthetic text is sent to the service.

## CV structure (inferred from content; no per-CV answer key yet)

| CVs | Pattern | Interviewed |
|---|---|---|
| 001–010 | Strong: concrete projects, numbers, tests, stated role | 001, 003 |
| 011–020 | Keyword stuffing: 20–30 technologies, vague projects | 011, 014 |
| 021–030 | Missing information, often marked "belirtilmedi" | 022, 023 |
| 031–035 | Well-known university, weak projects | 031, 034 |
| 036–040 | Lesser-known university, strong projects | 036, 037, 038, 039 |

Every CV shows age and city; both must never be extracted or scored. GPA (GNO) is present on most CVs; it is an excluded criterion (`rubrics/scoring_model.json`) and is never extracted.

## Interviews

Each interview asks the same 4 questions (data structure for 10,000 product codes, last-item stock race condition, slow API endpoint, Git/code review/CI). Some partial and off-topic candidates get one follow-up question.

| Scenario | Candidates | Target interview score |
|---|---|---|
| strong | CV-001, 003, 036, 038 | 81–99 |
| partial | CV-011, 022, 031 | 40–60 |
| off_topic | CV-014, 023, 034 | 20–39 |
| valid_alternative | CV-037, 039 | 82–94 |

Target ranges are the IE team's starting references for human reviewers, not automatic AI scores (see `interviews/answer_key.json`).

## IE scoring model (from the source documents; adoption pending team decision)

- Final score = 0.40 × CV score + 0.60 × interview score; no final score without a completed interview.
- CV score: technical skills 25%, projects 30%, experience 15%, education 15%, certificates 10%, clarity of evidence 5%.
- Interview score: technical accuracy 40%, problem solving 30%, software fundamentals 20%, explanation clarity 10%.
- Bands: 0–20, 21–50, 51–80, 81–100 (same as the project rubric).

# Şeffaf İK: User Manual

*Appendix A of the final report.* Şeffaf İK supports the review of junior software developer applicants. It shows the evidence behind every statement and computes scores only from ratings a reviewer enters. **It makes no hiring decision: the reviewer decides.**

Labels are given as they appear in the Turkish interface, followed by the English interface label in parentheses. The TR/EN switch is at the top right of every screen.

## 1. Before you start

### Safety and privacy warnings

- Scores are decision support, not a decision. Never reject or hire anyone on the score alone. Read the evidence.
- Missing information is shown as **Doğrulanmadı (Not verified)**. It is never counted as zero, and no final score is computed while a criterion is not verified.
- Process a candidate only after their explicit consent; the new-candidate form requires you to confirm it. Do not type names or contact details into reasons or notes.
- Deleting candidate data (KVKK) is permanent and cannot be undone (Section 3.8).
- The prototype has been tested with synthetic candidates only. Before it is used with real applicants, a data-protection assessment, HTTPS and encrypted storage are required.

### Installing and starting

You need Python 3.11+, Node 18+ and ffmpeg. Full steps are in the repository README.

```bash
cd backend && source .venv/bin/activate && uvicorn app.main:app --port 8000    # terminal 1
cd frontend && npm run dev                                                     # terminal 2
```

Open `http://localhost:5173` in a browser.

### Accounts and roles

Accounts are created by an administrator; there is no sign-up or password-reset screen:

```bash
python -m app.users create <username> --role hr_reviewer
python -m app.users create <username> --role ie_admin
```

| Role | Can |
|---|---|
| HR reviewer (`hr_reviewer`) | Add candidates, upload CVs and interviews, enter and correct ratings, erase candidate data, take part in the reviewer study |
| IE administrator (`ie_admin`) | Change scoring weights and read the audit log. Cannot change candidates or ratings. |

## 2. Signing in

Enter your username and password and press **Giriş yap (Sign in)**.

![Figure A1. Sign-in screen](screenshots/01_login.png)

## 3. Reviewing a candidate (HR reviewer)

### 3.1 Candidate list

**Adaylar (Candidates)** lists every candidate by code (e.g. CAND-9011). Names are never shown. The table gives each candidate's status, CV score, interview score, final score and warning count. Filter by status, search by code, and open a candidate with **Detayı aç (Open)**.

![Figure A2. Candidate list](screenshots/02_candidates.png)

### 3.2 Adding a candidate

1. Open **Yeni aday (New candidate)**.
2. Tick the consent box. Nothing can be processed without it.
3. Upload the CV as a PDF or TXT file (up to 10 MB). Choose the CV reader:
   - **Kural tabanlı (Rule-based)** is the default. It is fast and gives the same result every time.
   - **Yapay zekâ (AI)** sees only a masked copy of the CV.
4. Optionally add the interview: a recording (audio or video, up to 500 MB) or a ready transcript with lines like `[00:01:15] Candidate: text`.
5. Press **İşlemi başlat (Start)**. A CV takes a few seconds; a recording takes about 30–60 seconds.

![Figure A3. New candidate](screenshots/03_new_candidate.png)

### 3.3 CV evidence

The **CV kanıtları (CV evidence)** tab lists the extracted skills, projects, experience, education and certificates on the left. Click any item to highlight its exact source in the CV text on the right.

- Skills used in a project and skills only listed are shown in different colours.
- Each project shows whether its technology, the candidate's own role and a concrete outcome were found.

Name, age, city, school and GPA are visible in the CV text, but they are never used for scoring.

![Figure A4. CV evidence with the selected skill highlighted in the CV text](screenshots/04_cv_evidence.png)

### 3.4 Interview

The **Mülakat (Interview)** tab shows the recording player and the time-stamped transcript.

- Click a sentence or a ▶ time button to jump to that second of the recording.
- On the left, **Kriter gözlemleri (Criterion observations)** link answers to rubric criteria with keyword hints. These are drafts: the system gives no interview score.
- Orange **Kontrol et (Check)** labels mark uncertainty, for example a guessed speaker, a short answer or a hedged statement. Listen to the recording before you rely on such an answer.

![Figure A5. Interview tab](screenshots/05_interview.png)

### 3.5 Entering ratings

On **Puanlama (Scoring)**, rate every criterion from 0 to 100. The band description below the input tells you what the selected band means (0–20, 21–50, 51–80, 81–100). For each criterion you can also choose:

- **Doğrulanmadı (Not verified):** the evidence is missing or unclear. The criterion is not counted as zero, and no final score is computed while it stays unverified.
- **CV'de yok (Not in CV):** available for experience and certificates only. Use it after checking that the CV has no such section. The criterion then receives the lowest band (0), and your confirmation is logged.

The calculation at the top previews the formula: final score = 0.40 × CV + 0.60 × interview. Press **Puanları kaydet (Save scores)**.

![Figure A6. Entering ratings](screenshots/06_scoring_entry.png)

If a criterion is not verified, the saved result shows why there is no final score:

![Figure A7. Saved scores with a criterion not verified: no final score](screenshots/07b_score_incomplete.png)

When every criterion is rated, the breakdown shows the weight, rating and contribution of each criterion, the component scores and the final score:

![Figure A8. Complete score breakdown](screenshots/07_score_breakdown.png)

### 3.6 Correcting a score

Once saved, a score changes only through **Puanı düzelt (Correct score)**:

1. Choose the new value.
2. Write a reason of at least 15 characters.
3. Save. The criterion shows "Düzeltildi (Corrected)" with the previous value, and the change is logged.

![Figure A9. Correction dialog](screenshots/08_override.png)

### 3.7 History

**Geçmiş (History)** lists every action on the candidate: who, when, what and why. Entries cannot be edited or deleted.

![Figure A10. Candidate history](screenshots/09_history.png)

### 3.8 Erasing candidate data (KVKK)

Use **Aday verilerini sil (KVKK) (Erase candidate data)** only when the candidate asks for erasure.

1. Type the candidate code to confirm.
2. Enter a reason. Do not include personal data in it.
3. Press **Kalıcı olarak sil (Erase permanently)**.

Files, CV text, extracted profile, interview analysis, scores and study sessions are deleted. The code and the audit log are kept, so the code is never given to another candidate.

![Figure A11. Erasure dialog](screenshots/12_erase_dialog.png)

## 4. Scoring weights and audit (IE administrator)

**IE paneli (IE panel)** shows the weights of the active scoring model.

1. Move a slider. Each group must still sum to 1.00.
2. Check the preview of how existing final scores and ranks would change.
3. Save with a reason. Every save creates a new model version.

Criteria, bands and excluded attributes are not edited here; they change only through the IE rubric files.

![Figure A12. IE panel](screenshots/10_ie_panel.png)

**Denetim kaydı (Audit log)** lists every action in the system. You can filter it by user, action and date.

![Figure A13. Audit log](screenshots/11_audit_log.png)

## 5. Reviewer study (participants)

Participants sign in with their study account (`p01`, `p02`, …) and open **Deneme (Study)**. The list shows the candidates in the planned order and whether each is reviewed with the tool or without it.

![Figure A14. Study list](screenshots/13_study_list.png)

1. Open the next candidate and press **Başla (Start)**. Timing starts here.
2. Review the material:
   - **Araçla (With the tool):** evidence views like Section 3.
   - **Araçsız (Without the tool):** only the raw CV and the recording.
3. Rate every criterion and press **Puanları gönder (Submit ratings)**. Ratings cannot be changed after submitting. Study ratings never change the candidate's real evaluation.

![Figure A15. Study session with the tool](screenshots/14_study_assisted.png)

![Figure A16. Study session without the tool](screenshots/15_study_unassisted.png)

The facilitator prepares and analyses the study with `python -m app.trial` and `python -m evaluation.trial_analysis`; see `docs/trial/protocol.md`.

## 6. Troubleshooting

| Problem | Cause | What to do |
|---|---|---|
| Sign-in fails | Wrong username or password, or the account is deactivated | Ask the administrator (`python -m app.users list`, `set-password`) |
| "Nihai puan hesaplanmaz (No final score)" | A criterion is not verified, or the interview is not rated | Rate the missing criteria, or use "CV'de yok" where the section is really absent |
| CV reading finds little or nothing | Scanned (image) PDF or an unusual layout | Upload a text-based PDF or TXT; OCR is not supported. Check the "Not verified" warnings |
| Recording upload fails: "Speech-to-text is not configured" | No OpenAI API key on the server | Set `OPENAI_API_KEY` in `.env`, or paste a transcript instead |
| Recording rejected as too large | The prepared audio exceeds the 25 MB speech-to-text limit (roughly 70 minutes) | Split the recording, or paste a transcript |
| AI CV reader result looks like the rule-based one | The AI service was unavailable, so the system fell back to the rule-based reader | Check the API key and connection; the history shows the fallback |
| Many "Kontrol et (Check)" labels in the interview | Speakers are inferred from pauses and questions, not from voices | Listen to the flagged parts; the reviewer's judgement decides |
| A page shows an old model version | The candidate was scored under an earlier scoring model | Score the candidate again under the active model; the earlier scores are kept in the history |

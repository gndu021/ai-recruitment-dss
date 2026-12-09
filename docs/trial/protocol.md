# Reviewer study protocol (Week 12)

**Purpose.** Measure two requirements from the Assignment 2 analysis:

- **R9 (review time):** assisted review is at least 30% faster than unassisted review.
- **R10 (agreement):** reviewers who use the tool agree on rubric bands with Cohen's kappa ≥ 0.61.

The study also collects perceived usability (SUS) and workload (raw NASA-TLX).

**Approval.** The instructor approved this study on 2026-12-10. Final report template, Section 7.4: *"Any activity with human participants needs instructor approval first."*

**Scope.** The study uses only synthetic candidates (IE dataset v2: written CVs and text-to-speech interviews). Participants are 4–6 volunteers who did not build the system. No personal data is collected beyond the answers described in "Data collected" below. No real hiring decision is made.

## 1. Design

- **Within-subject, counterbalanced.** Every participant reviews the same 4 candidates: 2 with the tool (*assisted*) and 2 without (*unassisted*).
- **Sets.** The candidates are split into set X (the first two) and set Y (the last two). Each participant is assigned to one of four groups, so each set is reviewed in both conditions and in both orders:

| Group | First block | Second block |
|---|---|---|
| G1 | X assisted | Y unassisted |
| G2 | Y unassisted | X assisted |
| G3 | X unassisted | Y assisted |
| G4 | Y assisted | X unassisted |

- **Assignment.** Participant 1 → G1, participant 2 → G2, and so on, cycling through the groups. With 4 participants, every candidate is rated by 2 people in each condition, which gives the pairs needed for kappa.
- **What each condition shows.**
  - *Assisted:* the full tool. CV evidence is highlighted in the CV, and the interview transcript has clickable timestamps and rubric hints.
  - *Unassisted:* only the raw CV text and the recording player. The server does not send the extracted evidence or the transcript.
  - Neither condition shows the candidate's stored evaluation.
- **Same rating form in both conditions.** It has 10 criteria with their band descriptions; "Not verified" and "Not in CV" can be selected.

## 2. Roles

| Role | Who | Tasks |
|---|---|---|
| Facilitator | IE (Human Factors and Validation lead) | Runs the sessions, reads the script, notes interruptions, hands out the questionnaires |
| Technical support | One SWE member | Prepares the laptop and accounts, solves technical problems |
| Participant | 4–6 volunteers | Reviews and rates the candidates |

## 3. Preparation (one day before)

Run the commands from `backend/` on the study laptop.

1. **Start the application** (see the README). Check that it opens at `http://localhost:5173`.
2. **Load the study candidates.** The command uses cached data, so there is no API cost:

   ```bash
   python -m app.trial load-candidates --ids CV-001 CV-011 CV-031 CV-036
   ```

   This creates `CAND-9001`, `CAND-9011`, `CAND-9031` and `CAND-9036`. The IE team may choose four different candidates from the twelve with recordings. Keep two candidates per set and avoid putting two very similar profiles in the same set.
3. **Create one `hr_reviewer` account per participant**, named by code only (`p01`, `p02`, …; no names):

   ```bash
   python -m app.users create p01 --role hr_reviewer
   ```
4. **Plan the sessions.** Participants are listed in recruitment order; candidates are listed as X1 X2 Y1 Y2:

   ```bash
   python -m app.trial plan --participants p01 p02 p03 p04 --candidates CAND-9001 CAND-9011 CAND-9031 CAND-9036
   python -m app.trial status
   ```
5. **Run a pilot** with a team member. Then reset that account (`python -m app.trial reset --participants pilot --yes`) and confirm that the audio plays.
6. **Print the materials:** consent forms (`consent_form.md`), questionnaires (`questionnaires.md`) and this script.

## 4. Session script (about 60 minutes per participant)

1. **Welcome (5 min).** Explain the purpose, read the consent form, answer questions and collect the signed form. Say clearly: *"We are testing the tool, not you. You may stop at any time."*
2. **Training (5 min).** Show the rubric bands and the rating form on a training candidate that is not in the study (any other loaded candidate). Show "Not verified" and "Not in CV".
3. **Block 1 (about 20 min).**
   - Log the participant in (`p0x`) and open **Study**.
   - For each candidate, the participant opens it, presses **Start** when ready, reviews it, rates it and presses **Submit**.
   - The facilitator does not help with ratings and notes any interruption with its time.
4. **Questionnaire after block 1 (3 min).**
   - NASA-TLX for this block, every time.
   - SUS only if the block was *assisted*.
5. **Block 2 (about 20 min).** The same procedure in the other condition.
6. **Questionnaire after block 2 (3 min).** The same rule as after block 1.
7. **Close (4 min).** Ask two questions and note the answers: *"What helped you most?"* and *"What slowed you down?"* Thank the participant.

**Timing rules**

- The clock runs from **Start** to **Submit**.
- If an interruption lasts more than 1 minute (technical problem or break), note its duration on the facilitator sheet and in `interruptions.csv` (`participant,candidate,minutes`). The analysis subtracts it (`--interruptions`) and lists it in the report.
- Do not tell participants their times.

## 5. Data collected

| Data | Where | Identifier |
|---|---|---|
| Review time and ratings per candidate | Database, table `trial_sessions` (audit-logged) | Participant code `p0x` |
| SUS and NASA-TLX answers | `questionnaire.csv` (template: `questionnaire_template.csv`) | Participant code |
| Facilitator notes (interruptions, closing answers) | Facilitator sheet | Participant code |
| Signed consent forms | Paper, kept by the facilitator | Name: the only place where it appears |

The link between a participant's name and their code is not stored anywhere. After the course, the facilitator destroys the consent forms and deletes the study accounts and data, unless the instructor requires them to be kept.

## 6. Analysis

From `backend/`:

```bash
python -m evaluation.trial_analysis --questionnaire ../docs/trial/questionnaire.csv \
    --interruptions ../docs/trial/interruptions.csv      # omit when there were none
```

The command writes `backend/evaluation/reports/trial_results.md` with:

- **R9:** mean minutes per candidate in each condition and the time reduction with a 95% bootstrap interval.
- **R10:** pooled Cohen's kappa per condition with a 95% interval, kappa per participant pair, linearly weighted kappa, exact agreement and within-one-band agreement.
- **Questionnaires:** SUS and NASA-TLX means.

Report every value, including targets that are not met. The sample is small and exploratory, and all candidates are synthetic.

## 7. Facilitator checklist

- [ ] Instructor approval recorded (2026-12-10)
- [ ] Candidates loaded and plan created; `status` shows 4 sessions per participant
- [ ] Pilot run done and pilot account reset
- [ ] Consent forms, questionnaires and facilitator sheet printed
- [ ] After each participant: questionnaire rows entered in `questionnaire.csv`
- [ ] After the study: analysis run, report committed, accounts deactivated (`python -m app.users deactivate p01`)

# Questionnaires

Participant code: ______  Block: ☐ 1 ☐ 2  Condition: ☐ assisted ☐ unassisted

Fill in **NASA-TLX after every block**, and **SUS only after the assisted block**. Enter the answers in `questionnaire.csv`, one row per participant and block, with the columns of `questionnaire_template.csv`.

## NASA Task Load Index (raw TLX)

Mark each scale from 0 to 100 in steps of 5. Score it as written; do not reverse any scale.

| Column | Scale | 0 means | 100 means |
|---|---|---|---|
| `tlx_mental` | Mental demand: how mentally demanding was the task? | Very low | Very high |
| `tlx_physical` | Physical demand: how physically demanding was the task? | Very low | Very high |
| `tlx_temporal` | Temporal demand: how hurried or rushed was the pace? | Very low | Very high |
| `tlx_performance` | Performance: how successful were you in doing what you were asked? | Perfect | Failure |
| `tlx_effort` | Effort: how hard did you have to work to reach your level of performance? | Very low | Very high |
| `tlx_frustration` | Frustration: how insecure, discouraged, irritated, stressed or annoyed were you? | Very low | Very high |

The raw TLX score is the mean of the six scales (higher = more workload).

## System Usability Scale (SUS), after the assisted block only

Answer each statement from 1 (strongly disagree) to 5 (strongly agree). Columns `sus1` … `sus10`.

1. I think that I would like to use this system frequently.
2. I found the system unnecessarily complex.
3. I thought the system was easy to use.
4. I think that I would need the support of a technical person to be able to use this system.
5. I found the various functions in this system were well integrated.
6. I thought there was too much inconsistency in this system.
7. I would imagine that most people would learn to use this system very quickly.
8. I found the system very cumbersome to use.
9. I felt very confident using the system.
10. I needed to learn a lot of things before I could get going with this system.

**Scoring** (Brooke, 1996; computed by `evaluation/trial_analysis.py`):

- Odd items score (answer − 1).
- Even items score (5 − answer).
- The sum of the ten item scores, multiplied by 2.5, gives a value from 0 to 100.

**Language note.** If participants answer in Turkish, use a published, validated Turkish translation of SUS and cite it in the report. Do not translate the items ad hoc.

## Closing questions (facilitator notes)

- What helped you most?
- What slowed you down?

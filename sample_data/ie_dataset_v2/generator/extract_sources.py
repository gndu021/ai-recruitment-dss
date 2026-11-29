"""Build the machine-readable parts of IE dataset v2 from the IE team's source PDFs.

Usage (from the repository root):
    backend/.venv/bin/python sample_data/ie_dataset_v2/generator/extract_sources.py

Outputs (next to this folder):
    cv_pdf/CV-NNN.pdf              one PDF per CV (split from source/cvs.pdf)
    cv_txt/CV-NNN.txt              column-aware reference text (XY-cut reading order)
    interviews/scripts/CV-NNN.json interview turns with speaker and question id
    interviews/answer_key.json     fixed questions, expected concepts, scoring model, target ranges

The source PDFs are never modified. Re-running is deterministic.
"""
import json
import re
from pathlib import Path

import pdfplumber
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "source"

# --- Column-aware text extraction (recursive XY-cut) -------------------------------
COLUMN_GAP = 12.0   # min horizontal whitespace (pt) between columns
BLOCK_GAP = 8.0     # min vertical whitespace (pt) between blocks
LINE_TOL = 3.0      # words whose tops differ less than this share a line
HEADER_REACH = 30.0 # a section header is glued to the content below it (never cut away from it)


def _gaps(intervals, min_gap):
    """Return (gap_size, cut_position) for whitespace gaps between merged intervals."""
    merged = []
    for lo, hi in sorted(intervals):
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return [(b[0] - a[1], (a[1] + b[0]) / 2) for a, b in zip(merged, merged[1:]) if b[0] - a[1] >= min_gap]


def _lines(words):
    rows = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if rows and abs(rows[-1][0]["top"] - w["top"]) < LINE_TOL:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [" ".join(w["text"] for w in sorted(r, key=lambda w: w["x0"])) for r in rows]


def xy_cut(words):
    """Recursive XY-cut: split at the single widest whitespace gap (vertical gaps win ties),
    so columns are read left to right and blocks top to bottom."""
    if not words:
        return []
    v = [(size, 1, cut) for size, cut in _gaps([(w["x0"], w["x1"]) for w in words], COLUMN_GAP)]
    h = [(size, 0, cut) for size, cut in _gaps(
        [(w["top"], w["bottom"] + (HEADER_REACH if w.get("header") else 0)) for w in words], BLOCK_GAP)]
    if not v and not h:
        return _lines(words)
    _, vertical, cut = max(v + h)
    if vertical:
        first = [w for w in words if (w["x0"] + w["x1"]) / 2 < cut]
    else:
        first = [w for w in words if (w["top"] + w["bottom"]) / 2 < cut]
    rest = [w for w in words if w not in first]
    return xy_cut(first) + xy_cut(rest)


def _mark_headers(words):
    """Flag words on short ALL-CAPS lines (section headers such as 'TEKNİK BECERİLER')."""
    rows = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if rows and abs(rows[-1][0]["top"] - w["top"]) < LINE_TOL:
            rows[-1].append(w)
        else:
            rows.append([w])
    for row in rows:
        # Words on one visual line may belong to different columns; group them by x proximity.
        row.sort(key=lambda w: w["x0"])
        groups = [[row[0]]]
        for w in row[1:]:
            (groups[-1].append(w) if w["x0"] - groups[-1][-1]["x1"] < COLUMN_GAP else groups.append([w]))
        for g in groups:
            text = " ".join(w["text"] for w in g)
            if len(g) <= 5 and any(c.isalpha() for c in text) and text == text.upper():
                for w in g:
                    w["header"] = True
    return words


def page_text(page) -> str:
    words = _mark_headers(page.extract_words(keep_blank_chars=False, use_text_flow=False, x_tolerance=1.5))
    return "\n".join(xy_cut(words)).strip() + "\n"


# --- CVs ---------------------------------------------------------------------------
CV_ID_RE = re.compile(r"\bCV-(\d{3})\s*/\s*040\b")


def build_cvs() -> list[str]:
    (ROOT / "cv_pdf").mkdir(exist_ok=True)
    (ROOT / "cv_txt").mkdir(exist_ok=True)
    reader = PdfReader(SRC / "cvs.pdf")
    ids = []
    with pdfplumber.open(SRC / "cvs.pdf") as pdf:
        for i, page in enumerate(pdf.pages):
            text = page_text(page)
            m = CV_ID_RE.search(text)
            if not m:
                raise ValueError(f"Page {i + 1}: CV id footer not found")
            cid = f"CV-{m.group(1)}"
            ids.append(cid)
            (ROOT / "cv_txt" / f"{cid}.txt").write_text(text, encoding="utf-8")
            writer = PdfWriter()
            writer.add_page(reader.pages[i])
            with open(ROOT / "cv_pdf" / f"{cid}.pdf", "wb") as f:
                writer.write(f)
    if ids != [f"CV-{n:03d}" for n in range(1, 41)]:
        raise ValueError(f"Unexpected CV order/ids: {ids}")
    return ids


# --- Interviews --------------------------------------------------------------------
FOOTER_RE = re.compile(r"^SENTETİK DEMO VERİSİ \| Junior Software Developer \d+$")
TITLE_RE = re.compile(r"^(CV-\d{3}) \| (.+)$")
FIELD_RE = re.compile(r"^Alan: (.+?) • Kaynak CV: (CV-\d{3})$")
TURN_RE = re.compile(r"^(MÜLAKATÇI|ADAY): (.*)$")
SPEAKERS = {"MÜLAKATÇI": "interviewer", "ADAY": "candidate"}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def parse_fixed_questions(first_page: str) -> list[str]:
    text = first_page.split("Tüm adaylara sorulan sabit sorular", 1)[1]
    text = text.split("Veri tamamen kurgusaldır", 1)[0]
    parts = re.split(r"(?m)^(\d)\. ", text)
    return [_norm(parts[i + 1]) for i in range(1, len(parts) - 1, 2)]


def parse_interview(page_text_: str, questions: list[str]) -> dict:
    lines = [l for l in page_text_.splitlines() if l.strip() and not FOOTER_RE.match(l.strip())]
    title = TITLE_RE.match(lines[0])
    field = FIELD_RE.match(lines[1])
    if not title or not field or title.group(1) != field.group(2):
        raise ValueError(f"Unexpected interview header: {lines[:2]}")
    turns = []
    for line in lines[2:]:
        m = TURN_RE.match(line)
        if m:
            turns.append({"speaker": SPEAKERS[m.group(1)], "text": m.group(2)})
        elif turns:
            turns[-1]["text"] += " " + line
        else:
            raise ValueError(f"Text before first turn: {line}")
    current = None
    for t in turns:
        t["text"] = _norm(t["text"])
        if t["speaker"] == "interviewer":
            if t["text"] in questions:
                current = f"q{questions.index(t['text']) + 1}"
                t["question_id"] = current
            elif current and current.startswith("q") and not t["text"].startswith("Yanıtların için teşekkürler"):
                t["question_id"] = f"{current.split('_')[0]}_followup"
                current = t["question_id"]
            else:
                current = None
                t["question_id"] = None
        else:
            t["question_id"] = current
    asked = [t["question_id"] for t in turns if t["speaker"] == "interviewer" and t["question_id"] in
             {f"q{i}" for i in range(1, 5)}]
    if asked != ["q1", "q2", "q3", "q4"]:
        raise ValueError(f"{title.group(1)}: fixed questions not asked in order: {asked}")
    return {"interview_id": f"INT-{title.group(1)}", "candidate": title.group(1), "name": title.group(2),
            "field": field.group(1), "language": "tr", "turns": turns}


def build_interviews(cv_ids: list[str]) -> list[dict]:
    out_dir = ROOT / "interviews" / "scripts"
    out_dir.mkdir(parents=True, exist_ok=True)
    with pdfplumber.open(SRC / "interview_transcripts.pdf") as pdf:
        pages = [p.extract_text() for p in pdf.pages]
    questions = parse_fixed_questions(pages[0])
    if len(questions) != 4:
        raise ValueError(f"Expected 4 fixed questions, got {questions}")
    interviews = [parse_interview(p, questions) for p in pages[1:]]
    for iv in interviews:
        if iv["candidate"] not in cv_ids:
            raise ValueError(f"{iv['candidate']} has no CV")
        (out_dir / f"{iv['candidate']}.json").write_text(json.dumps(iv, ensure_ascii=False, indent=2) + "\n",
                                                         encoding="utf-8")
    return interviews, questions


# --- Interview answer key ----------------------------------------------------------
TARGET_RE = re.compile(r"^(CV-\d{3}) (.+?) (güçlü|kısmi|konudan sapan|geçerli alternatif) (\d+)[–-](\d+)$")
SCENARIOS = {"güçlü": "strong", "kısmi": "partial", "konudan sapan": "off_topic",
             "geçerli alternatif": "valid_alternative"}


def build_answer_key(questions: list[str], interviews: list[dict]) -> None:
    with pdfplumber.open(SRC / "interview_answer_key.pdf") as pdf:
        text = "\n".join(p.extract_text() for p in pdf.pages)
    expected = [_norm(m) for m in re.findall(r"Beklenen: (.+?)(?=\nSoru \d|\nÖrnek performans)", text, re.S)]
    if len(expected) != 4:
        raise ValueError(f"Expected 4 'Beklenen' blocks, got {len(expected)}")
    targets = []
    for line in text.splitlines():
        m = TARGET_RE.match(line.strip())
        if m:
            targets.append({"candidate": m.group(1), "scenario": SCENARIOS[m.group(3)],
                            "scenario_tr": m.group(3), "target_range": [int(m.group(4)), int(m.group(5))]})
    if {t["candidate"] for t in targets} != {iv["candidate"] for iv in interviews}:
        raise ValueError("Answer key candidates do not match interview transcripts")
    key = {
        "source": "source/interview_answer_key.pdf",
        "note": "Target ranges are starting references for the synthetic transcripts, reviewed by human "
                "evaluators. They are not CV scores and must not be read as automatic AI scores.",
        "scoring_model": {
            "dimensions": {"technical_accuracy": 0.40, "problem_solving": 0.30,
                           "software_fundamentals": 0.20, "explanation_clarity": 0.10},
            "dimension_scale": [0, 100],
            "bands": ["0-20", "21-50", "51-80", "81-100"],
            "rules": [
                "Do not require the expected keyword; accept justified, technically valid alternatives.",
                "Link wrong or vague parts to the turn's timestamp with a direct quote.",
                "Mark parts that are unintelligible in the recording as not_verified.",
                "Fluency, accent, tone of voice, age, gender and university name are not scoring criteria.",
                "CV information must not flow into the interview score automatically.",
            ],
        },
        "final_score_model": {"cv": 0.40, "interview": 0.60,
                              "rule": "No final score for candidates without a completed interview."},
        "questions": [{"id": f"q{i + 1}", "text_tr": q, "expected_tr": e}
                      for i, (q, e) in enumerate(zip(questions, expected))],
        "targets": targets,
    }
    (ROOT / "interviews" / "answer_key.json").write_text(json.dumps(key, ensure_ascii=False, indent=2) + "\n",
                                                        encoding="utf-8")


def main() -> None:
    cv_ids = build_cvs()
    interviews, questions = build_interviews(cv_ids)
    build_answer_key(questions, interviews)
    print(f"{len(cv_ids)} CVs, {len(interviews)} interviews, {len(questions)} fixed questions")


if __name__ == "__main__":
    main()

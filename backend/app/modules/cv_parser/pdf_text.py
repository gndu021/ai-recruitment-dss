"""Local PDF text extraction with column-aware reading order (recursive XY-cut).

CVs often use sidebars and multi-column layouts; plain text extraction interleaves columns.
XY-cut splits the page at its widest whitespace gap (vertical gaps win ties), so columns are
read left to right and blocks top to bottom. ALL-CAPS section headers are glued to the
content below them. Runs locally (project_guide.md 2.2 rule 4: the raw text is the ground
truth for snippet verification).
"""
from pathlib import Path

import pdfplumber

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


def extract_pdf_text(path: str | Path) -> str:
    """Text of every page in reading order; pages are separated by a form feed (\f)."""
    with pdfplumber.open(str(path)) as pdf:
        pages = [page_text(page) for page in pdf.pages]
    return "\f".join(pages)

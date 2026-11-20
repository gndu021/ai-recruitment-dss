"""Rule-based baseline CV extractor (extractor="rule_based_v0").

Returns the ExtractedProfileData contract (app/schemas/cv.py). Missing sections are
"not_verified" - never assumed absent. The LLM extractor (feat/cv-extraction) must
return the same shape and pass verify_snippets().
"""
import re

SECTIONS = {
    "education": r"education",
    "skills": r"skills?|technologies",
    "projects": r"projects?",
    "experience": r"experience|work history",
}
HEADER_RE = re.compile(
    r"^\s*(" + "|".join(f"(?P<{k}>{v})" for k, v in SECTIONS.items()) + r")\s*:?\s*$",
    re.IGNORECASE | re.MULTILINE)
DEGREE_RE = re.compile(
    r"^(?P<degree>(?:B|M|Ph)\.?\s?(?:Sc|Eng|A|S|D)\.?|Bachelor(?:'s)?|Master(?:'s)?|Associate(?:'s)?)"
    r"\s+(?:of\s+|in\s+)?(?P<field>[^,]+)", re.IGNORECASE)
TITLE_SEP = " - "


def _split_sections(text: str) -> dict[str, tuple[int, int]]:
    matches = list(HEADER_RE.finditer(text))
    out = {}
    for i, m in enumerate(matches):
        key = next(k for k in SECTIONS if m.group(k))
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        out.setdefault(key, (m.end(), end))
    return out


def _lines(text: str, bounds):
    if bounds is None:
        return
    start, end = bounds
    pos = start
    for raw in text[start:end].splitlines(keepends=True):
        stripped = raw.strip()
        if stripped:
            s = pos + raw.index(stripped)
            yield stripped, s
        pos += len(raw)


def _span(text: str, s: int, e: int) -> dict:
    return {"source_snippet": text[s:e], "char_start": s, "char_end": e,
            "page_num": None, "verification_status": "verified"}


def _skills(text, bounds):
    items = []
    for line, s in _lines(text, bounds):
        for m in re.finditer(r"[^,]+", line):
            part = m.group().strip()
            if part:
                ps = s + m.start() + m.group().index(part)
                items.append({"name": part, **_span(text, ps, ps + len(part))})
    return items


def _titled(line: str):
    if TITLE_SEP in line:
        title, summary = line.split(TITLE_SEP, 1)
        return title.strip(), summary.strip()
    return line, None


def _mentions(line: str, skill_names: list[str]) -> list[str]:
    return [n for n in skill_names if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", line, re.IGNORECASE)]


def parse_cv(text: str) -> dict:
    b = _split_sections(text)
    skills = _skills(text, b.get("skills"))
    names = [s["name"] for s in skills]

    projects = []
    for line, s in _lines(text, b.get("projects")):
        title, summary = _titled(line)
        projects.append({"title": title, "summary": summary, "tech_stack": _mentions(line, names),
                         **_span(text, s, s + len(line))})

    experience = []
    for line, s in _lines(text, b.get("experience")):
        title, summary = _titled(line)
        experience.append({"title": title, "summary": summary, **_span(text, s, s + len(line))})

    education = []
    for line, s in _lines(text, b.get("education")):
        m = DEGREE_RE.match(line)
        education.append({"degree": m.group("degree") if m else None,
                          "field": m.group("field").strip() if m else None,
                          **_span(text, s, s + len(line))})

    sections = {"skills": skills, "projects": projects, "education": education, "experience": experience}
    return {
        **sections,
        "section_status": {k: "verified" if v else "not_verified" for k, v in sections.items()},
        "extraction_confidence": None,
        "extractor": "rule_based_v0",
    }

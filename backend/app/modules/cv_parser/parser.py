"""CV text -> skills, projects, education with exact source snippets.

Missing sections are reported as status="not_verified" (never assumed absent).
"""
import re

SECTIONS = {
    "education": r"education",
    "skills": r"skills?|technologies",
    "projects": r"projects?",
    "experience": r"experience|work history",
}
HEADER_RE = re.compile(r"^\s*(" + "|".join(f"(?P<{k}>{v})" for k, v in SECTIONS.items()) + r")\s*:?\s*$",
                       re.IGNORECASE | re.MULTILINE)


def _split_sections(text: str) -> dict:
    found = []
    for m in HEADER_RE.finditer(text):
        key = next(k for k in SECTIONS if m.group(k))
        found.append((key, m.end()))
    heads = [(m.start(), m.end()) for m in HEADER_RE.finditer(text)]
    out = {}
    for i, (key, start) in enumerate(found):
        end = heads[i + 1][0] if i + 1 < len(heads) else len(text)
        out[key] = (start, end)
    return out


def _lines(text: str, start: int, end: int):
    pos = start
    for raw in text[start:end].splitlines(keepends=True):
        stripped = raw.strip()
        if stripped:
            s = pos + raw.index(stripped)
            yield stripped, s, s + len(stripped)
        pos += len(raw)


def _section_items(text: str, bounds, split_commas=False) -> dict:
    if bounds is None:
        return {"status": "not_verified", "items": [],
                "note": "Section not found in CV; absence is not assumed."}
    items = []
    for line, s, e in _lines(text, *bounds):
        parts = [p.strip() for p in line.split(",")] if split_commas else [line]
        for p in parts:
            if p:
                ps = text.index(p, s)
                items.append({"value": p, "source_snippet": text[ps:ps + len(p)],
                              "char_start": ps, "char_end": ps + len(p)})
    return {"status": "verified" if items else "not_verified", "items": items}


def parse_cv(text: str) -> dict:
    b = _split_sections(text)
    return {
        "education": _section_items(text, b.get("education")),
        "skills": _section_items(text, b.get("skills"), split_commas=True),
        "projects": _section_items(text, b.get("projects")),
        "experience": _section_items(text, b.get("experience")),
    }

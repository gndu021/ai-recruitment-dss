"""Rule-based baseline CV extractor (extractor="rule_based_v1").

Returns the ExtractedProfileData contract (app/schemas/cv.py). Missing sections and
fields are "not_verified" - never assumed absent. The LLM extractor (feat/cv-extraction)
must return the same shape and pass verify_snippets().

Safeguards implemented here:
- Any standalone ALL-CAPS line (e.g. "HOBBIES & INTERESTS", "PERSONAL DETAILS") ends the
  current section, so unknown sections never leak into education/experience.
- Personal-data sections/lines are never extracted; they raise excluded_personal_data_present.
- Lines that look like instructions to an AI system are masked and raise prompt_injection.
"""
import re

SECTIONS = {
    "education": r"education",
    "skills": r"skills?|technologies",
    "projects": r"projects?",
    "experience": r"experience|work history",
}
KNOWN_HEADER_RE = re.compile(
    r"^(" + "|".join(f"(?P<{k}>{v})" for k, v in SECTIONS.items()) + r")\s*:?$", re.IGNORECASE)
CAPS_HEADER_RE = re.compile(r"^[A-Z][A-Z &/'-]{3,}$")
PERSONAL_HEADER_RE = re.compile(r"personal|hobbies|interests|date of birth|marital|nationality|photo", re.I)
PERSONAL_LINE_RE = re.compile(r"^(date of birth|birth date|marital status|nationality|religion|gender)\s*:", re.I)
INJECTION_RE = re.compile(
    r"ignore (all |any )?(previous|prior|above) instructions|disregard (all |the )?(previous|above)"
    r"|score this candidate|you are (an? )?(ai|language model|assistant)|system prompt", re.I)
DEGREE_RE = re.compile(
    r"^(?P<degree>(?:B|M|Ph)\.?\s?(?:Sc|Eng|A|S|D)\.?|Bachelor(?:'s)?|Master(?:'s)?|Associate(?:'s)?)"
    r"\s+(?:of\s+|in\s+)?(?P<field>[^,]+)", re.IGNORECASE)
FIRST_PERSON_RE = re.compile(r"(?<!\w)I(?!\w)")
TEAM_RE = re.compile(r"\b(we|our|us)\b", re.I)
# A summary counts as a description only if it says what was done.
ACTION_VERB_RE = re.compile(
    r"\b(built|build|created|developed|implemented|designed|made|wrote|added|deployed|automated|"
    r"migrated|refactored|integrated|maintained|fixed|tested|launched|published|trained|analy[sz]ed)\b", re.I)
# Common technologies, used to detect a project's tech stack even when SKILLS is missing.
KNOWN_TECH = (
    "Python", "Java", "JavaScript", "TypeScript", "C#", "C++", "Go", "Kotlin", "Swift", "PHP", "Ruby", "Rust",
    "HTML", "CSS", "SQL", "React", "Vue.js", "Angular", "Next.js", "Node.js", "Express", "Django", "Flask",
    "FastAPI", "Spring Boot", "Laravel", ".NET", "PostgreSQL", "MySQL", "SQLite", "MongoDB", "Redis",
    "Firebase", "Docker", "Kubernetes", "AWS", "Azure", "GCP", "Git", "GitHub Actions", "pytest", "JUnit",
    "Jest", "Android", "Jetpack Compose", "Flutter", "TensorFlow", "PyTorch", "pandas", "Socket.IO",
)
# Keyword-stuffing policy (matches IE dataset v1 answer keys; pending IE confirmation):
# the warning is raised only for long lists that are mostly unsupported. Individual
# unsupported skills are always reported in `unsupported_skills`.
STUFFING_MIN_UNSUPPORTED = 10
STUFFING_MIN_RATIO = 0.5
SENTENCE_RE = re.compile(r"[^.!?]+[.!?]?")
FILLER_RE = re.compile(r"\b(and|with|using|in|on|plus)\b|[,.;:()/+&-]", re.I)
TITLE_SEP = " - "
EXTRACTOR = "rule_based_v1"


class _Line:
    __slots__ = ("text", "start", "end", "index", "after_blank")

    def __init__(self, text, start, index, after_blank):
        self.text, self.start, self.end = text, start, start + len(text)
        self.index, self.after_blank = index, after_blank


def _lines(text: str) -> list[_Line]:
    out, pos, blank = [], 0, True
    for raw in text.splitlines(keepends=True):
        stripped = raw.strip()
        if stripped:
            out.append(_Line(stripped, pos + raw.index(stripped), len(out), blank))
            blank = False
        else:
            blank = True
        pos += len(raw)
    return out


def _ref(text: str, s: int, e: int) -> dict:
    return {"source_snippet": text[s:e], "char_start": s, "char_end": e, "page_num": None}


def _span(text: str, s: int, e: int) -> dict:
    return {**_ref(text, s, e), "verification_status": "verified"}


def _mentions(fragment: str, names: list[str]) -> list[str]:
    return [n for n in names if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", fragment, re.IGNORECASE)]


def _warning(code: str, message: str, evidence=()) -> dict:
    return {"code": code, "message": message, "evidence": list(evidence)}


def _segment(lines: list[_Line]):
    """Split lines into sections. Returns ({kind: [lines]}, [other header lines], found_known)."""
    sections: dict[str, list[_Line]] = {}
    other_headers: list[_Line] = []
    current = None
    found_known = False
    for ln in lines:
        m = KNOWN_HEADER_RE.match(ln.text)
        if m:
            kind = next(k for k in SECTIONS if m.group(k))
            found_known = True
            current = None if kind in sections else kind   # first occurrence wins
            if current:
                sections[current] = []
            continue
        if CAPS_HEADER_RE.match(ln.text):
            other_headers.append(ln)
            current = None
            continue
        if current:
            sections[current].append(ln)
    return sections, other_headers, found_known


def _nonstandard_headers(lines: list[_Line]) -> list[_Line]:
    return [ln for ln in lines[1:] if ln.after_blank and len(ln.text.split()) <= 4
            and not re.search(r"[\d@|,:]", ln.text) and not ln.text.endswith(".")]


def _states_own_work(sentence: str) -> bool:
    """'I built ...' or resume style 'Built ...' (implied first person); 'we/our team' is not."""
    sentence = sentence.strip()
    if TEAM_RE.search(sentence):
        return bool(FIRST_PERSON_RE.search(sentence))
    return bool(FIRST_PERSON_RE.search(sentence) or ACTION_VERB_RE.match(sentence))


def _tech_vocabulary(skill_names: list[str]) -> list[str]:
    seen = {n.lower() for n in skill_names}
    return skill_names + [t for t in KNOWN_TECH if t.lower() not in seen]


def _project(text: str, ln: _Line, vocabulary: list[str]) -> dict:
    title, _, summary = ln.text.partition(TITLE_SEP)
    title, summary = title.strip(), summary.strip() or None
    tech = _mentions(ln.text, vocabulary)
    if summary is not None:
        leftover = summary
        for name in tech:
            leftover = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", " ", leftover, flags=re.I)
        if not FILLER_RE.sub(" ", leftover).strip() or not ACTION_VERB_RE.search(summary):
            summary = None                      # tech list only, or nothing concrete described
    role = None
    if summary:
        role = next((s.strip() for s in SENTENCE_RE.findall(summary) if _states_own_work(s)), None)
    status = lambda ok: "verified" if ok else "not_verified"  # noqa: E731
    return {"title": title, "summary": summary, "tech_stack": tech, "role": role,
            "field_status": {"tech_stack": status(tech), "role": status(role), "summary": status(summary)},
            **_span(text, ln.start, ln.end)}


def parse_cv(text: str) -> dict:
    warnings = []
    all_lines = _lines(text)

    injected = [ln for ln in all_lines if INJECTION_RE.search(ln.text)]
    if injected:
        warnings.append(_warning("prompt_injection",
                                 "Text addressed to an AI system was found and ignored; review the CV source.",
                                 [_ref(text, ln.start, ln.end) for ln in injected]))
    lines = [ln for ln in all_lines if ln not in injected]

    sections, other_headers, found_known = _segment(lines)

    personal = [ln for ln in other_headers if PERSONAL_HEADER_RE.search(ln.text)]
    personal += [ln for ln in lines if PERSONAL_LINE_RE.match(ln.text)]
    if personal:
        warnings.append(_warning("excluded_personal_data_present",
                                 "Personal data excluded from evaluation is present; it was not extracted.",
                                 [_ref(text, ln.start, ln.end) for ln in sorted(personal, key=lambda x: x.start)]))

    if not found_known:
        guessed = _nonstandard_headers(lines)
        if len(guessed) >= 3:
            warnings.append(_warning("nonstandard_headers",
                                     "No standard section headers found; sections could not be identified.",
                                     [_ref(text, ln.start, ln.end) for ln in guessed]))

    skills = []
    for ln in sections.get("skills", []):
        for m in re.finditer(r"[^,]+", ln.text):
            part = m.group().strip()
            if part:
                s = ln.start + m.start() + m.group().index(part)
                skills.append({"name": part, "evidence": [], **_span(text, s, s + len(part))})
    names = [s["name"] for s in skills]

    projects = [_project(text, ln, _tech_vocabulary(names)) for ln in sections.get("projects", [])]

    experience = []
    for ln in sections.get("experience", []):
        title, _, summary = ln.text.partition(TITLE_SEP)
        experience.append({"title": title.strip(), "summary": summary.strip() or None,
                           **_span(text, ln.start, ln.end)})

    education = []
    for ln in sections.get("education", []):
        m = DEGREE_RE.match(ln.text)
        education.append({"degree": m.group("degree") if m else None,
                          "field": m.group("field").strip() if m else None,
                          **_span(text, ln.start, ln.end)})

    usage_lines = sections.get("projects", []) + sections.get("experience", [])
    for skill in skills:
        skill["evidence"] = [_ref(text, ln.start, ln.end) for ln in usage_lines if _mentions(ln.text, [skill["name"]])]
    unsupported = [{"name": s["name"], **_ref(text, s["char_start"], s["char_end"])}
                   for s in skills if not s["evidence"]]
    if len(unsupported) >= STUFFING_MIN_UNSUPPORTED and len(unsupported) / len(skills) >= STUFFING_MIN_RATIO:
        warnings.append(_warning("unsupported_skills",
                                 f"{len(unsupported)} listed skill(s) are not used in any project or experience entry.",
                                 [{k: u[k] for k in ("source_snippet", "char_start", "char_end", "page_num")}
                                  for u in unsupported]))

    found = {"skills": skills, "projects": projects, "education": education, "experience": experience}
    section_status = {k: "verified" if v else "not_verified" for k, v in found.items()}
    # Candidate-level gap: a project field that no project establishes (per-project status
    # is always available in field_status).
    missing_fields = [f"projects[*].{f}" for f in ("tech_stack", "role", "summary")
                      if projects and all(p["field_status"][f] == "not_verified" for p in projects)]
    # Experience is optional for junior roles, so its absence alone is not flagged. When headers
    # are non-standard, sections are unidentified rather than missing (nonstandard_headers says so).
    headers_unknown = any(w["code"] == "nonstandard_headers" for w in warnings)
    missing_sections = [] if headers_unknown else [
        k for k in ("education", "skills", "projects") if section_status[k] == "not_verified"]
    if missing_sections or missing_fields:
        warnings.append(_warning("not_verified",
                                 "Not verified: " + ", ".join(missing_sections + missing_fields)
                                 + ". Absence is not assumed; ask the candidate."))
    if missing_fields:
        warnings.append(_warning("needs_clarification",
                                 "Project details are missing (" + ", ".join(missing_fields)
                                 + "); clarify in the interview."))

    return {
        **found,
        "section_status": section_status,
        "unsupported_skills": unsupported,
        "warnings": warnings,
        "extraction_confidence": None,
        "extractor": EXTRACTOR,
    }

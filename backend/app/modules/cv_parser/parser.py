"""Rule-based baseline CV extractor (extractor="rule_based_v2": English + Turkish CVs).

Returns the ExtractedProfileData contract (app/schemas/cv.py). Missing sections and
fields are "not_verified" - never assumed absent. The LLM extractor (feat/cv-extraction)
must return the same shape and pass verify_snippets().

Safeguards implemented here:
- Any standalone ALL-CAPS line (e.g. "HOBBIES & INTERESTS", "PERSONAL DETAILS") ends the
  current section, so unknown sections never leak into education/experience.
- Personal-data sections/lines are never extracted; they raise excluded_personal_data_present.
- Lines that look like instructions to an AI system are masked and raise prompt_injection.
- GPA/GNO, graduation year, age and institution names are never extracted (excluded criteria).

Layouts: one-line entries ("Title - summary", IE dataset v1) and multi-line blocks
(title, optional "Tech · Tech" line, wrapped description; IE dataset v2). Every value that is
returned is a verbatim slice of the raw text.
"""
import re

# Header patterns are matched against fold() of the line (lower case, all Turkish i variants -> i,
# because PDFs often lose the dot: "EĞITIM"). Certificates are checked before education
# ("EĞİTİM VE SERTİFİKALAR" is a certificates section).
SECTIONS = {
    "certificates": r"certificat(?:es|ions?)|sertifikalar|sertifikalar ve kurslar|eğitim ve sertifikalar|kurslar",
    "education": r"education|eğitim|öğrenim|eğitim bilgileri",
    "skills": r"skills?|technologies|teknik beceriler|beceriler|yetenekler|teknik yetkinlikler",
    "projects": r"projects?|(?:seçili |kişisel )?projeler(?: ve uygulama örnekleri)?|üzerinde çalıştığım projeler",
    "experience": r"experience|work history|deneyim(?: / staj)?|iş deneyimi|staj(?:lar)?|deneyim ve staj",
}
CORE_SECTIONS = ("education", "skills", "projects", "experience")
CAPS = "A-ZÇĞİÖŞÜ"
CAPS_HEADER_RE = re.compile(rf"^[{CAPS}][{CAPS}0-9 &/'.-]{{3,}}$")
# "SYNTHETIC TEST DATA · ..." style banner/footer lines end the current section.
BANNER_RE = re.compile(rf"^[{CAPS}]{{2,}}(?: [{CAPS}]{{2,}})+ · ")
BULLET_RE = re.compile(r"^[•▪◦●*–-]\s*")
TECH_SEP = " · "
DATE_LINE_RE = re.compile(r"^(?:\d{2}[./])?\d{4}\s*(?:[–-]\s*(?:(?:\d{2}[./])?\d{4}|present|günümüz|devam ediyor))?"
                          r"|^\d{4} (?:yazı|kışı|summer|winter)$", re.I)
INSTITUTION_RE = re.compile(r"üniversite|university|institute|enstitü|college|kolej|lise|high school|akademi", re.I)
# Excluded from scoring (rubrics/scoring_model.json): never extracted as education content.
EXCLUDED_EDU_RE = re.compile(r"\b(?:gpa|gno|not ortalaması|mezuniyet|graduat)|^\d{4}\b|^[\d\s.,/:–-]+$", re.I)
SENTENCE_END_RE = re.compile(r"[.!?…)]$")
# Turkish first person singular (geliştirdim, yazdım, kurdum, düşürdüm, geliştiriyorum) and
# first person plural (geliştirdik) verb endings.
TR_FIRST_PERSON_RE = re.compile(r"\w+(?:[dt][ıiuü]m|[ıiuü]yorum)(?!\w)")
TR_TEAM_RE = re.compile(r"\w+[dt][ıiuü]k(?!\w)|\b(?:ekip(?:imiz|çe)?|takım(?:ımız|ca)?|birlikte)\b", re.I)
TR_PAST_RE = re.compile(r"\w+(?:[dt][ıiuü]|[dt][ıiuü]m|[dt][ıiuü]k|[ıiuü]yor(?:um)?)(?!\w)")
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
EXTRACTOR = "rule_based_v2"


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


def fold(text: str) -> str:
    return text.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()


SECTIONS_FOLDED = {k: re.compile(rf"^(?:{fold(v)})\s*:?$") for k, v in SECTIONS.items()}


def _header_kind(text: str) -> str | None:
    folded = fold(text.strip())
    return next((k for k, rx in SECTIONS_FOLDED.items() if rx.match(folded)), None)


def _segment(lines: list[_Line]):
    """Split lines into sections. Returns ({kind: [lines]}, [other header lines], found_known)."""
    sections: dict[str, list[_Line]] = {}
    other_headers: list[_Line] = []
    current = None
    found_known = False
    for ln in lines:
        kind = _header_kind(ln.text)
        if kind:
            found_known = found_known or kind in CORE_SECTIONS
            current = None if kind in sections else kind   # first occurrence wins
            if current:
                sections[current] = []
            continue
        if CAPS_HEADER_RE.match(ln.text) or BANNER_RE.match(ln.text):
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
    """'I built ...', resume style 'Built ...' (implied first person) or Turkish first person
    ('geliştirdim'); 'we/our team' or 'geliştirdik' alone is not the candidate's own work."""
    sentence = sentence.strip()
    if TR_FIRST_PERSON_RE.search(sentence):
        return True
    if TEAM_RE.search(sentence) or TR_TEAM_RE.search(sentence):
        return bool(FIRST_PERSON_RE.search(sentence))
    return bool(FIRST_PERSON_RE.search(sentence) or ACTION_VERB_RE.match(sentence))


def _describes_work(text: str) -> bool:
    return bool(ACTION_VERB_RE.search(text) or TR_PAST_RE.search(text))


def _is_tech_line(text: str) -> bool:
    parts = text.split(TECH_SEP)
    return (len(parts) >= 2 and ":" not in text and not SENTENCE_END_RE.search(text)
            and all(0 < len(p.split()) <= 3 for p in parts))


def _is_block_title(lines: list[_Line], i: int) -> bool:
    """Start of a multi-line entry: first line, a line followed by a tech/date line, or a short
    line without final punctuation right after a finished sentence."""
    ln = lines[i]
    if i == 0:
        return True
    if _is_tech_line(ln.text) or DATE_LINE_RE.match(ln.text):
        return False
    nxt = lines[i + 1].text if i + 1 < len(lines) else ""
    if _is_tech_line(nxt) or DATE_LINE_RE.match(nxt):
        return True
    prev = lines[i - 1].text
    finished = SENTENCE_END_RE.search(prev) or _is_tech_line(prev) or DATE_LINE_RE.match(prev)
    return bool(finished) and len(ln.text.split()) <= 6 and not SENTENCE_END_RE.search(ln.text)


def _uses_blocks(lines: list[_Line]) -> bool:
    """Multi-line layout: a tech or date line exists, or several lines and none uses the
    one-line 'Title - summary' form."""
    if any(_is_tech_line(ln.text) or DATE_LINE_RE.match(ln.text) for ln in lines):
        return True
    return len(lines) > 1 and not any(TITLE_SEP in ln.text for ln in lines)


def _blocks(lines: list[_Line]) -> list[list[_Line]]:
    blocks: list[list[_Line]] = []
    for i in range(len(lines)):
        if _is_block_title(lines, i):
            blocks.append([lines[i]])
        else:
            blocks[-1].append(lines[i])
    return blocks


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


def _block_project(text: str, block: list[_Line], vocabulary: list[str]) -> dict:
    title_ln, rest = block[0], block[1:]
    tech_lines = [ln for ln in rest if _is_tech_line(ln.text)]
    desc = [ln for ln in rest if ln not in tech_lines and not DATE_LINE_RE.match(ln.text)]
    tech = [p.strip() for ln in tech_lines for p in ln.text.split(TECH_SEP)]
    summary = text[desc[0].start:desc[-1].end] if desc else None
    if summary is not None:
        tech += [t for t in _mentions(summary, vocabulary) if t.lower() not in {x.lower() for x in tech}]
        if not _describes_work(summary):
            summary = None
    role = None
    if summary:
        role = next((s.strip() for s in SENTENCE_RE.findall(summary) if _states_own_work(s)), None)
    status = lambda ok: "verified" if ok else "not_verified"  # noqa: E731
    return {"title": title_ln.text, "summary": summary, "tech_stack": tech, "role": role,
            "field_status": {"tech_stack": status(tech), "role": status(role), "summary": status(summary)},
            **_span(text, title_ln.start, block[-1].end)}


def _block_experience(text: str, block: list[_Line]) -> dict:
    desc = [ln for ln in block[1:] if not DATE_LINE_RE.match(ln.text)]
    return {"title": block[0].text, "summary": text[desc[0].start:desc[-1].end] if desc else None,
            **_span(text, block[0].start, block[-1].end)}


def _education(text: str, lines: list[_Line]) -> list[dict]:
    """Degree and field only. Institution, GPA/GNO and graduation year are excluded criteria."""
    items = []
    for ln in lines:
        m = DEGREE_RE.match(ln.text)
        if m:
            items.append({"degree": m.group("degree"), "field": m.group("field").strip(),
                          **_span(text, ln.start, ln.end)})
            continue
        if "coursework" in ln.text.lower() or "dersler" in fold(ln.text):
            items.append({"degree": None, "field": None, **_span(text, ln.start, ln.end)})
            continue
        part = ln.text.split(TECH_SEP)[0].strip()
        if not part or INSTITUTION_RE.search(part) or EXCLUDED_EDU_RE.search(part):
            continue
        s = ln.start + ln.text.index(part)
        items.append({"degree": None, "field": part, **_span(text, s, s + len(part))})
    return items


def _certificates(text: str, lines: list[_Line]) -> list[dict]:
    """One item per bullet (continuation lines belong to the previous bullet)."""
    groups: list[list[_Line]] = []
    bullets = any(BULLET_RE.match(ln.text) for ln in lines)
    for ln in lines:
        if not groups or not bullets or BULLET_RE.match(ln.text):
            groups.append([ln])
        else:
            groups[-1].append(ln)
    items = []
    for g in groups:
        first = BULLET_RE.sub("", g[0].text)
        s = g[0].start + (len(g[0].text) - len(first))
        name = re.split(r"\s+[—–-]\s+|\s+—$", first)[0].strip(" —–-")
        items.append({"name": name or first, **_span(text, s, g[-1].end)})
    return items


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
        body = BULLET_RE.sub("", ln.text)
        offset = ln.start + len(ln.text) - len(body)
        for m in re.finditer(r"[^,]+", body):
            part = m.group().strip()
            if part:
                s = offset + m.start() + m.group().index(part)
                skills.append({"name": part, "evidence": [], **_span(text, s, s + len(part))})
    names = [s["name"] for s in skills]
    vocabulary = _tech_vocabulary(names)

    project_lines = sections.get("projects", [])
    if _uses_blocks(project_lines):
        projects = [_block_project(text, b, vocabulary) for b in _blocks(project_lines)]
    else:
        projects = [_project(text, ln, vocabulary) for ln in project_lines]

    experience_lines = sections.get("experience", [])
    if _uses_blocks(experience_lines):
        experience = [_block_experience(text, b) for b in _blocks(experience_lines)]
    else:
        experience = []
        for ln in experience_lines:
            title, _, summary = ln.text.partition(TITLE_SEP)
            experience.append({"title": title.strip(), "summary": summary.strip() or None,
                               **_span(text, ln.start, ln.end)})

    education = _education(text, sections.get("education", []))
    certificates = _certificates(text, sections.get("certificates", []))

    found = {"skills": skills, "projects": projects, "education": education, "experience": experience,
             "certificates": certificates}
    usage = [(ln.start, ln.end) for ln in project_lines + experience_lines]
    return finalize_profile(text, found, usage, warnings, EXTRACTOR)


def finalize_profile(text: str, found: dict, usage_spans: list[tuple[int, int]], warnings: list[dict],
                     extractor: str, extraction_confidence: float | None = None) -> dict:
    """Signals derived the same way for every extractor (rule-based or LLM): skill usage
    evidence, unsupported skills / keyword stuffing, section status and not_verified gaps.

    found: {skills, projects, education, experience, certificates} with grounded snippets.
    usage_spans: (start, end) of project/experience lines where listed skills may be used.
    """
    skills, projects = found["skills"], found["projects"]
    for skill in skills:
        skill["evidence"] = [_ref(text, s, e) for s, e in usage_spans if _mentions(text[s:e], [skill["name"]])]
    unsupported = [{"name": s["name"], **_ref(text, s["char_start"], s["char_end"])}
                   for s in skills if not s["evidence"]]
    if len(unsupported) >= STUFFING_MIN_UNSUPPORTED and len(unsupported) / len(skills) >= STUFFING_MIN_RATIO:
        warnings.append(_warning("unsupported_skills",
                                 f"{len(unsupported)} listed skill(s) are not used in any project or experience entry.",
                                 [{k: u[k] for k in ("source_snippet", "char_start", "char_end", "page_num")}
                                  for u in unsupported]))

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
        "extraction_confidence": extraction_confidence,
        "extractor": extractor,
    }

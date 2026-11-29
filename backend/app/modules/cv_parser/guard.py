"""Hallucination guard (project_guide.md 2.2 rule 4).

Every item returned by any extractor (rule-based or LLM) must quote the raw CV text
verbatim. Items that fail this check must be rejected or marked not_verified.
"""

SECTIONS = ("skills", "projects", "education", "experience", "certificates", "unsupported_skills")


def _refs(profile: dict):
    for section in SECTIONS:
        for i, item in enumerate(profile.get(section, [])):
            yield f"{section}[{i}]", item
            for j, ev in enumerate(item.get("evidence", []) if section == "skills" else []):
                yield f"{section}[{i}].evidence[{j}]", ev
    for i, warning in enumerate(profile.get("warnings", [])):
        for j, ev in enumerate(warning.get("evidence", [])):
            yield f"warnings[{i}].evidence[{j}]", ev


def verify_snippets(profile: dict, raw_text: str) -> list[str]:
    """Return a list of problems; an empty list means every snippet is grounded."""
    errors = []
    for where, ref in _refs(profile):
        snippet = ref.get("source_snippet")
        start, end = ref.get("char_start"), ref.get("char_end")
        if not snippet:
            errors.append(f"{where}: missing source_snippet")
        elif snippet not in raw_text:
            errors.append(f"{where}: source_snippet not found in CV text")
        elif start is not None and raw_text[start:end] != snippet:
            errors.append(f"{where}: char_start/char_end do not match source_snippet")
    return errors

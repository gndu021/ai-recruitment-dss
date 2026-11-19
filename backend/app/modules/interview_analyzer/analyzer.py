"""Timestamped transcript parsing + rubric-based, evidence-linked reviewer comments."""
import re

LINE_RE = re.compile(r"^\[(\d{2}):(\d{2}):(\d{2})\]\s*([^:]+):\s*(.+)$")
HEDGES = ("not sure", "i think", "um,", "maybe", "i guess", "don't know")


def transcribe(audio_path: str) -> list[dict]:
    """Adapter stub: plug in a speech-to-text provider (see CLAUDE.md)."""
    raise NotImplementedError("Speech-to-text provider not configured yet (feat/interview-analysis).")


def parse_transcript(text: str) -> list[dict]:
    segs = []
    for line in text.splitlines():
        m = LINE_RE.match(line.strip())
        if m:
            h, mi, s, speaker, content = m.groups()
            segs.append({"timestamp": f"{h}:{mi}:{s}", "seconds": int(h) * 3600 + int(mi) * 60 + int(s),
                         "speaker": speaker.strip(), "text": content.strip()})
    return segs


def analyze_interview(text: str, rubric: dict) -> dict:
    segments = parse_transcript(text)
    comments = []
    for seg in segments:
        if seg["speaker"].lower() != "candidate":
            continue
        low = seg["text"].lower()
        for c in rubric["criteria"]:
            if "interview" not in c.get("evidence_sources", []):
                continue
            hits = [k for k in c.get("keywords", []) if k in low]
            if not hits:
                continue
            hedged = any(h in low for h in HEDGES)
            short = len(seg["text"].split()) < 8
            uncertain = hedged or short or len(hits) == 1
            comments.append({
                "criterion": c["id"],
                "timestamp": seg["timestamp"], "seconds": seg["seconds"],
                "evidence_quote": seg["text"],
                "matched_keywords": hits,
                "comment": f"Candidate response touches on: {', '.join(hits)}.",
                "uncertainty": {"flag": uncertain, "reasons": [r for r, v in
                                [("hedged_language", hedged), ("short_answer", short),
                                 ("single_keyword_match", len(hits) == 1)] if v]},
                "requires_human_review": True,
            })
    return {"segments": segments, "comments": comments, "decision_support_only": True}

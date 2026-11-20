"""Timestamped transcript parsing + rubric-based, evidence-linked observations.

Returns the InterviewAnalysisData contract (app/schemas/interview.py). This keyword
baseline is replaced by Whisper + LLM critique in feat/interview-analysis.
"""
import re

LINE_RE = re.compile(r"^\[(\d{2}):(\d{2}):(\d{2})\]\s*([^:]+):\s*(.+)$")
HEDGES = ("not sure", "i think", "um,", "maybe", "i guess", "don't know")
INTERVIEWER = "interviewer"
CANDIDATE = "candidate"


def transcribe(media_path: str) -> list[dict]:
    """Adapter: ffmpeg -> 16kHz mono .mp3 -> OpenAI Whisper (project_guide.md 2.2 rules 1-2)."""
    raise NotImplementedError("Speech-to-text is implemented in feat/interview-analysis.")


def parse_transcript(text: str) -> list[dict]:
    segments = []
    for line in text.splitlines():
        m = LINE_RE.match(line.strip())
        if m:
            h, mi, s, speaker, content = m.groups()
            segments.append({"start_sec": float(int(h) * 3600 + int(mi) * 60 + int(s)), "end_sec": None,
                             "speaker": speaker.strip(), "text": content.strip(), "asr_confidence": None})
    for cur, nxt in zip(segments, segments[1:]):
        cur["end_sec"] = nxt["start_sec"]
    return segments


def _keyword_hits(text: str, keywords: list[str]) -> list[str]:
    return [k for k in keywords if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", text, re.IGNORECASE)]


def _fallback_criterion(rubric: dict) -> str | None:
    """First criterion whose only evidence source is the interview (rubric order)."""
    for c in rubric["criteria"]:
        if c.get("evidence_sources") == ["interview"]:
            return c["id"]
    return None


def _reasons(text: str, hits: list[str]) -> list[str]:
    low = text.lower()
    return [name for name, cond in (
        ("hedged_language", any(h in low for h in HEDGES)),
        ("short_answer", len(text.split()) < 8),
        ("single_keyword_match", len(hits) == 1),
        ("no_rubric_keyword_match", not hits),
    ) if cond]


def analyze_interview(text: str, rubric: dict) -> dict:
    segments = parse_transcript(text)
    fallback = _fallback_criterion(rubric)
    observations = []
    question_no, question_id = 0, None
    for seg in segments:
        speaker = seg["speaker"].lower()
        if speaker == INTERVIEWER:
            question_no += 1
            question_id = f"q{question_no}"
            continue
        if speaker != CANDIDATE:
            continue
        matched = False
        for c in rubric["criteria"]:
            if "interview" not in c.get("evidence_sources", []):
                continue
            hits = _keyword_hits(seg["text"], c.get("keywords", []))
            if not hits:
                continue
            matched = True
            reasons = _reasons(seg["text"], hits)
            observations.append({
                "question_id": question_id,
                "criterion_id": c["id"],
                "timestamp_start": seg["start_sec"],
                "timestamp_end": seg["end_sec"],
                "observation": f"Response touches on: {', '.join(hits)}.",
                "evidence_quote": seg["text"],
                "matched_keywords": hits,
                "uncertainty_flag": bool(reasons),
                "uncertainty_reasons": reasons,
                "requires_human_review": True,
            })
        if not matched and fallback:
            # Every candidate answer stays visible to the reviewer, flagged as uncertain.
            observations.append({
                "question_id": question_id,
                "criterion_id": fallback,
                "timestamp_start": seg["start_sec"],
                "timestamp_end": seg["end_sec"],
                "observation": "No rubric keywords matched; reviewer should assess this answer manually.",
                "evidence_quote": seg["text"],
                "matched_keywords": [],
                "uncertainty_flag": True,
                "uncertainty_reasons": _reasons(seg["text"], []),
                "requires_human_review": True,
            })
    return {"transcript_segments": segments, "rubric_observations": observations,
            "decision_support_only": True}

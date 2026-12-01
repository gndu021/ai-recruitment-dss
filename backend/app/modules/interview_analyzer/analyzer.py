"""Timestamped transcript parsing + rubric-based, evidence-linked observations.

Returns the InterviewAnalysisData contract (app/schemas/interview.py).
Audio path: transcribe() = audio.prepare_audio (ffmpeg, local) -> stt.transcribe_file (Whisper)
-> turns.whisper_to_segments (speaker turns) -> analyze_segments().
"""
import re
import tempfile
from pathlib import Path

from .audio import prepare_audio
from .stt import transcribe_file
from .turns import CANDIDATE, INTERVIEWER, whisper_to_segments

# "[HH:MM:SS] Speaker: text" or "[MM:SS] Speaker: text"
LINE_RE = re.compile(r"^\[(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\]\s*([^:]+):\s*(.+)$")
# Speaker names accepted in pasted transcripts (English and Turkish), mapped to canonical roles.
SPEAKER_ALIASES = {
    "interviewer": "interviewer", "görüşmeci": "interviewer", "mülakatçı": "interviewer", "mulakatci": "interviewer",
    "candidate": "candidate", "aday": "candidate",
}
HEDGES = ("not sure", "i think", "um,", "maybe", "i guess", "don't know",
          "emin değilim", "sanırım", "galiba", "herhalde", "bilmiyorum", "tam hatırlamıyorum", "belki")


def transcribe(media_path: str | Path, *, api_key: str | None, model: str = "whisper-1",
               language: str = "tr", prompt: str | None = None, client=None) -> tuple[list[dict], dict]:
    """ffmpeg -> 16 kHz mono .mp3 -> OpenAI Whisper -> speaker turns (project_guide.md 2.2 rules 1-2).

    Returns (transcript segments, raw Whisper response). The raw response is kept so turns can be
    re-derived offline and audited.
    """
    with tempfile.TemporaryDirectory() as tmp:
        audio = prepare_audio(media_path, Path(tmp) / "audio_16k_mono.mp3")
        raw = transcribe_file(audio, api_key=api_key, model=model, language=language, prompt=prompt,
                              client=client)
    return whisper_to_segments(raw), raw


def parse_transcript(text: str) -> list[dict]:
    segments = []
    for line in text.splitlines():
        m = LINE_RE.match(line.strip())
        if m:
            h, mi, s, speaker, content = m.groups()
            name = speaker.strip()
            speaker = SPEAKER_ALIASES.get(name.replace("İ", "i").lower(), name)
            segments.append({"start_sec": float(int(h or 0) * 3600 + int(mi) * 60 + int(s)), "end_sec": None,
                             "speaker": speaker, "text": content.strip(), "asr_confidence": None,
                             "speaker_source": "transcript", "uncertainty_reasons": []})
    for cur, nxt in zip(segments, segments[1:]):
        cur["end_sec"] = nxt["start_sec"]
    return segments


WORD_RE = re.compile(r"\w+")
EXTRA_TOKENS = 2          # a one-word keyword may be split into up to 3 words ("veritabanı" / "veri tabanı")


def _fold(text: str) -> str:
    """Case-fold for matching; Turkish dotted/dotless i are treated as the same letter."""
    return text.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()


def _keyword_hits(text: str, keywords: list[str]) -> list[str]:
    """Rubric keywords found in the text, ignoring case, spaces, hyphens and punctuation inside the
    keyword, but only on whole words: consecutive words of the text must join to exactly the
    keyword. "veri tabanı" matches `veritabanı`, "O 1" and "o1" match `O(1)`, "tradeoff" matches
    `trade-off`; "digit" never matches `git`. Speech-to-text spells compounds either way."""
    tokens = [_fold(t) for t in WORD_RE.findall(text)]
    hits = []
    for k in keywords:
        parts = [_fold(t) for t in WORD_RE.findall(k)]
        if not parts:
            continue
        target, max_len = "".join(parts), len(parts) + EXTRA_TOKENS
        found = False
        for i in range(len(tokens)):
            joined = ""
            for j in range(i, min(i + max_len, len(tokens))):
                joined += tokens[j]
                if joined == target:
                    found = True
                    break
                if not target.startswith(joined):
                    break
            if found:
                break
        if found:
            hits.append(k)
    return hits


def _fallback_criterion(rubric: dict) -> str | None:
    """First criterion whose only evidence source is the interview (rubric order)."""
    for c in rubric["criteria"]:
        if c.get("evidence_sources") == ["interview"]:
            return c["id"]
    return None


def _reasons(text: str, hits: list[str], segment: dict | None = None) -> list[str]:
    low = text.lower()
    inherited = list((segment or {}).get("uncertainty_reasons") or [])
    return inherited + [name for name, cond in (
        ("hedged_language", any(h in low for h in HEDGES)),
        ("short_answer", len(text.split()) < 8),
        ("single_keyword_match", len(hits) == 1),
        ("no_rubric_keyword_match", not hits),
    ) if cond]


def analyze_interview(text: str, rubric: dict) -> dict:
    """Analyze a timestamped text transcript ('[HH:MM:SS] Speaker: text' lines)."""
    return analyze_segments(parse_transcript(text), rubric)


def analyze_segments(segments: list[dict], rubric: dict) -> dict:
    """Rubric observations for candidate turns. Segment-level uncertainty (e.g. a heuristic
    speaker label or low ASR confidence) is carried into every observation drawn from it."""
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
            reasons = _reasons(seg["text"], hits, seg)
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
                "uncertainty_reasons": _reasons(seg["text"], [], seg),
                "requires_human_review": True,
            })
    return {"transcript_segments": segments, "rubric_observations": observations,
            "decision_support_only": True}

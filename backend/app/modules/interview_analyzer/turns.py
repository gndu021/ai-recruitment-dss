"""Whisper verbose_json -> speaker-attributed TranscriptSegment dicts.

Whisper returns accurate words and timestamps but no speaker labels, and its segments often
span a speaker change. We rebuild speaker turns from word timestamps:

1. Words are grouped into sentences (terminal . ? ! …).
2. A new turn starts before a sentence when the pause before it is long (>= pause_strong),
   or when the previous sentence was a question and a short pause follows (>= pause_weak).
3. Speakers: the opening turn and any turn ending with a question are the interviewer; the turn
   right after an interviewer question is the candidate. Remaining turns alternate speakers and
   are flagged `speaker_inferred_by_alternation` for human review.

This is a text/timing heuristic, not acoustic diarization: every segment carries
`speaker_source = "heuristic"` and the reviewer can correct speakers.
"""
import math
import re

INTERVIEWER = "interviewer"
CANDIDATE = "candidate"
SENTENCE_END = re.compile(r"[.?!…]+[\"'”’)]*$")
PAUSE_STRONG = 2.0
PAUSE_WEAK = 0.5
LOW_ASR_CONFIDENCE = 0.6


def _attach_punctuation(text: str, words: list[dict]) -> list[dict]:
    """Whisper word timestamps carry no punctuation; recover it from the full text.

    Walks the alphanumeric characters of `text` in step with each word and appends the
    punctuation that follows the word in the text (e.g. 'neden' -> 'neden?').
    """
    out, pos, n = [], 0, len(text)
    for w in words:
        token = w.get("word", "").strip()
        chars = [c for c in token if c.isalnum()]
        p, ok = pos, True
        for c in chars:
            while p < n and not text[p].isalnum():
                p += 1
            if p < n and text[p] == c:
                p += 1
            else:
                ok = False
                break
        if not ok or not chars:
            out.append({**w, "word": token})       # cannot align: keep the word without punctuation
            continue
        q = p
        while q < n and not text[q].isalnum() and not text[q].isspace():
            q += 1
        out.append({**w, "word": token + "".join(ch for ch in text[p:q] if ch in ".?!…,;:")})
        pos = p
    return out


def _sentences(words: list[dict]) -> list[dict]:
    out, cur = [], []
    for w in words:
        if not w.get("word", "").strip():
            continue
        cur.append(w)
        if SENTENCE_END.search(w["word"].strip()):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    sentences = []
    for i, ws in enumerate(out):
        text = " ".join(w["word"].strip() for w in ws)
        prev_end = out[i - 1][-1]["end"] if i else None
        sentences.append({"start": ws[0]["start"], "end": ws[-1]["end"], "text": text,
                          "question": text.rstrip("\"'”’) ").endswith("?"),
                          "gap_before": None if prev_end is None else ws[0]["start"] - prev_end})
    return sentences


def _confidence(segments: list[dict], start: float, end: float) -> float | None:
    """Duration-weighted mean of exp(avg_logprob) over Whisper segments overlapping [start, end]."""
    total = weight = 0.0
    for s in segments:
        overlap = min(end, s["end"]) - max(start, s["start"])
        if overlap > 0 and s.get("avg_logprob") is not None:
            total += overlap * math.exp(s["avg_logprob"])
            weight += overlap
    return round(min(1.0, total / weight), 3) if weight else None


def whisper_to_segments(raw: dict, *, pause_strong: float = PAUSE_STRONG,
                        pause_weak: float = PAUSE_WEAK) -> list[dict]:
    sentences = _sentences(_attach_punctuation(raw.get("text", ""), raw.get("words") or []))
    turns: list[list[dict]] = []
    for i, s in enumerate(sentences):
        gap = s["gap_before"]
        new_turn = i == 0 or gap >= pause_strong or (sentences[i - 1]["question"] and gap >= pause_weak)
        if new_turn:
            turns.append([s])
        else:
            turns[-1].append(s)

    # A question must be followed by an answer before the next question. If a question turn
    # directly follows another question turn, the answer was merged into it: split at the
    # longest pause inside the turn (the answer -> next question hand-over).
    split_turns: list[tuple[list[dict], bool]] = []   # (sentences, created_by_split)
    for i, turn in enumerate(turns):
        if (i and turn[-1]["question"] and turns[i - 1][-1]["question"] and len(turn) > 1
                and not turn[0]["question"]):
            cut = max(range(1, len(turn)), key=lambda k: turn[k]["gap_before"])
            split_turns += [(turn[:cut], True), (turn[cut:], True)]
        else:
            split_turns.append((turn, False))

    labels: list[tuple[str, bool]] = []          # (speaker, inferred_by_alternation)
    for i, (turn, _) in enumerate(split_turns):
        if turn[-1]["question"] or i == 0:
            labels.append((INTERVIEWER, False))
        elif split_turns[i - 1][0][-1]["question"]:
            labels.append((CANDIDATE, False))
        else:
            prev = labels[-1][0]
            labels.append((CANDIDATE if prev == INTERVIEWER else INTERVIEWER, True))

    segments = []
    for (turn, was_split), (speaker, inferred) in zip(split_turns, labels):
        start, end = turn[0]["start"], turn[-1]["end"]
        confidence = _confidence(raw.get("segments") or [], start, end)
        reasons = []
        if inferred:
            reasons.append("speaker_inferred_by_alternation")
        if was_split:
            reasons.append("turn_split_at_longest_pause")
        if confidence is not None and confidence < LOW_ASR_CONFIDENCE:
            reasons.append("low_asr_confidence")
        segments.append({"start_sec": round(start, 2), "end_sec": round(end, 2), "speaker": speaker,
                         "text": " ".join(s["text"] for s in turn), "asr_confidence": confidence,
                         "speaker_source": "heuristic", "uncertainty_reasons": reasons})
    return segments

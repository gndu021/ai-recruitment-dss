"""Speech-to-text adapter: OpenAI Whisper API (approved provider, CLAUDE.md 0.1).

Input must already be prepared by audio.prepare_audio() (16 kHz mono mp3). Returns the raw
`verbose_json` response (segments + word timestamps) as a plain dict so it can be cached and
re-processed offline by turns.whisper_to_segments().
"""
from pathlib import Path


class SttError(RuntimeError):
    pass


def transcribe_file(path: str | Path, *, api_key: str | None, model: str = "whisper-1",
                    language: str = "tr", prompt: str | None = None, client=None) -> dict:
    if client is None:
        if not api_key:
            raise SttError("OPENAI_API_KEY is not set; add it to .env to enable speech-to-text")
        from openai import OpenAI  # imported lazily so the rest of the app works without the SDK
        client = OpenAI(api_key=api_key)
    path = Path(path)
    if not path.is_file():
        raise SttError(f"Audio file not found: {path}")
    try:
        with path.open("rb") as f:
            response = client.audio.transcriptions.create(
                model=model, file=f, language=language, response_format="verbose_json",
                timestamp_granularities=["segment", "word"], **({"prompt": prompt} if prompt else {}))
    except Exception as e:  # network / auth / quota errors from the SDK
        raise SttError(f"Whisper transcription failed: {e}") from e
    raw = response.model_dump() if hasattr(response, "model_dump") else dict(response)
    if not raw.get("words"):
        raise SttError("Whisper response has no word timestamps")
    raw.pop("usage", None)
    return {**raw, "model": model, "prompt": prompt}

"""Local audio preparation (project_guide.md 2.2 rule 2): any media -> 16 kHz mono .mp3 via ffmpeg.

Runs entirely on the local machine; nothing is uploaded here.
"""
import shutil
import subprocess
from pathlib import Path

SAMPLE_RATE = 16_000
BITRATE = "48k"
# Whisper API upload limit is 25 MB; 16 kHz mono at 48 kbit/s is ~0.36 MB per minute.
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


class AudioError(RuntimeError):
    pass


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def prepare_audio(src: str | Path, dst: str | Path) -> Path:
    """Extract/convert the audio track of `src` to a 16 kHz mono mp3 at `dst`."""
    src, dst = Path(src), Path(dst)
    if not src.is_file():
        raise AudioError(f"Media file not found: {src}")
    if not ffmpeg_available():
        raise AudioError("ffmpeg is not installed (brew install ffmpeg / apt install ffmpeg)")
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn",
           "-ac", "1", "-ar", str(SAMPLE_RATE), "-b:a", BITRATE, "-f", "mp3", str(dst)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise AudioError(f"ffmpeg failed: {proc.stderr.strip()[:500]}")
    if dst.stat().st_size > MAX_UPLOAD_BYTES:
        raise AudioError(f"Prepared audio is {dst.stat().st_size} bytes; exceeds the 25 MB Whisper limit")
    return dst

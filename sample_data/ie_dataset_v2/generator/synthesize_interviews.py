"""Synthesize the 12 IE interview scripts into MP3 recordings with exact ground-truth timing.

Usage (from the repository root; needs internet access and ffmpeg):
    backend/.venv/bin/python sample_data/ie_dataset_v2/generator/synthesize_interviews.py
    ... --only CV-001            # one interview
    ... --swap-voices --out-dir sample_data/ie_dataset_v2/interviews/voice_swap
                                 # counterfactual: same text, voices swapped, separate folder

Each turn is synthesized separately with edge-tts (Microsoft Edge online TTS, free and
unofficial; voices may change over time, so the generated MP3s are committed), decoded to
PCM, joined with fixed pauses and encoded once. Because every turn's sample count is known,
start/end times are exact.

Outputs (in interviews/, or in --out-dir):
    audio/CV-NNN.mp3          the recording (24 kHz mono, 48 kbps)
    timing/CV-NNN.json        ground truth: one segment per turn with start/end seconds
    transcripts/CV-NNN.txt    "[HH:MM:SS] Speaker: text" (format read by interview_analyzer)
    audio/manifest.json       voices, tool versions, durations and checksums

Only fictional, synthetic text is sent to the TTS service. Speaker labels are not voiced.
"""
import argparse
import asyncio
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import edge_tts

ROOT = Path(__file__).resolve().parents[1] / "interviews"
SAMPLE_RATE = 24_000
BYTES_PER_SAMPLE = 2
VOICES = {"interviewer": "tr-TR-AhmetNeural", "candidate": "tr-TR-EmelNeural"}
LEAD_IN = 0.5
PAUSE_AFTER = {"interviewer": 0.6, "candidate": 0.9}
LABELS = {"interviewer": "Interviewer", "candidate": "Candidate"}
RETRIES = 3


async def _tts(text: str, voice: str, path: Path) -> None:
    for attempt in range(1, RETRIES + 1):
        try:
            await edge_tts.Communicate(text, voice).save(str(path))
            if path.stat().st_size > 0:
                return
        except Exception:  # noqa: BLE001 - network hiccups: retry, then re-raise
            if attempt == RETRIES:
                raise
        await asyncio.sleep(2 * attempt)
    raise RuntimeError(f"Empty audio for: {text[:40]}")


def _decode(path: Path) -> bytes:
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1",
                           "-ar", str(SAMPLE_RATE), "-"], check=True, capture_output=True).stdout


def _silence(seconds: float) -> bytes:
    return b"\x00" * (round(seconds * SAMPLE_RATE) * BYTES_PER_SAMPLE)


def _seconds(pcm: bytes) -> float:
    return len(pcm) / BYTES_PER_SAMPLE / SAMPLE_RATE


def _hhmmss(sec: float) -> str:
    s = int(sec)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


async def synthesize(script: dict, voices: dict, cache: Path, sem: asyncio.Semaphore) -> list[bytes]:
    async def one(turn):
        voice = voices[turn["speaker"]]
        key = hashlib.sha256(f"{voice}|{turn['text']}".encode()).hexdigest()[:16]
        path = cache / f"{key}.mp3"
        if not path.exists():
            async with sem:
                await _tts(turn["text"], voice, path)
        return _decode(path)
    return await asyncio.gather(*(one(t) for t in script["turns"]))


def assemble(script: dict, clips: list[bytes], out_stem: str, root: Path = ROOT) -> dict:
    pcm, segments, t = bytearray(_silence(LEAD_IN)), [], LEAD_IN
    for turn, clip in zip(script["turns"], clips):
        start, end = t, t + _seconds(clip)
        segments.append({"start_sec": round(start, 3), "end_sec": round(end, 3), "speaker": turn["speaker"],
                         "question_id": turn["question_id"], "text": turn["text"]})
        pause = _silence(PAUSE_AFTER[turn["speaker"]])
        pcm += clip + pause
        t = end + _seconds(pause)

    for sub in ("audio", "timing", "transcripts"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    mp3 = root / "audio" / f"{out_stem}.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "-",
                    "-codec:a", "libmp3lame", "-b:a", "48k", "-map_metadata", "-1", "-fflags", "+bitexact",
                    str(mp3)], input=bytes(pcm), check=True)
    timing = {"interview_id": script["interview_id"], "candidate": script["candidate"], "language": "tr",
              "audio": f"audio/{out_stem}.mp3", "duration_sec": round(_seconds(pcm), 3), "segments": segments}
    (root / "timing" / f"{out_stem}.json").write_text(json.dumps(timing, ensure_ascii=False, indent=2) + "\n",
                                                     encoding="utf-8")
    lines = [f"# Synthetic technical interview {script['interview_id']} (candidate {script['candidate']})"]
    lines += [f"[{_hhmmss(s['start_sec'])}] {LABELS[s['speaker']]}: {s['text']}" for s in segments]
    (root / "transcripts" / f"{out_stem}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"candidate": script["candidate"], "audio": timing["audio"], "duration_sec": timing["duration_sec"],
            "sha256": hashlib.sha256(mp3.read_bytes()).hexdigest()}


async def main_async(args) -> None:
    voices = dict(VOICES)
    if args.swap_voices:
        voices = {"interviewer": VOICES["candidate"], "candidate": VOICES["interviewer"]}
    scripts = sorted((ROOT / "scripts").glob("*.json"))
    if args.only:
        scripts = [p for p in scripts if p.stem in args.only]
    cache = Path(args.cache) if args.cache else Path(tempfile.gettempdir()) / "ie_v2_tts_cache"
    cache.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(4)
    out_root = Path(args.out_dir).resolve() if args.out_dir else ROOT
    entries = []
    for path in scripts:
        script = json.loads(path.read_text(encoding="utf-8"))
        clips = await synthesize(script, voices, cache, sem)
        entry = assemble(script, clips, f"{script['candidate']}{args.out_suffix}", out_root)
        entries.append(entry)
        print(f"{entry['candidate']}: {entry['duration_sec']:.1f}s")

    manifest_path = out_root / "audio" / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"recordings": {}}
    ffmpeg_version = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.split("\n")[0]
    manifest.update({"tts": f"edge-tts {edge_tts.__version__}", "encoder": ffmpeg_version,
                     "sample_rate": SAMPLE_RATE, "bitrate": "48k", "lead_in_sec": LEAD_IN,
                     "pause_after_sec": PAUSE_AFTER})
    for e in entries:
        manifest["recordings"][Path(e["audio"]).stem] = {**e, "voices": voices}
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", nargs="*", help="candidate ids, e.g. CV-001 CV-011")
    ap.add_argument("--swap-voices", action="store_true", help="counterfactual: swap interviewer/candidate voices")
    ap.add_argument("--out-suffix", default="", help="suffix for output names")
    ap.add_argument("--out-dir", help="output folder with audio/, timing/, transcripts/ (default: interviews/)")
    ap.add_argument("--cache", help="per-turn TTS cache directory (default: system temp)")
    asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    main()

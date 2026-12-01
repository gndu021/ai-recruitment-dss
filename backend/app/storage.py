"""Candidate file storage under STORAGE_PATH (gitignored, CLAUDE.md 6).

Layout: <STORAGE_PATH>/candidates/<candidate_id>/interview/recording<ext>
        <STORAGE_PATH>/candidates/<candidate_id>/cv/cv<ext>
Paths stored in the database are relative to STORAGE_PATH so the folder can move.
"""
import hashlib
import shutil
from pathlib import Path

from fastapi import HTTPException, UploadFile

from . import config

INTERVIEW_MEDIA_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".flac", ".webm", ".mp4", ".mov",
                              ".mkv"}
CV_EXTENSIONS = {".pdf", ".txt"}
CHUNK = 1024 * 1024


def interview_dir(candidate_id) -> Path:
    return config.STORAGE_PATH / "candidates" / str(candidate_id) / "interview"


def cv_dir(candidate_id) -> Path:
    return config.STORAGE_PATH / "candidates" / str(candidate_id) / "cv"


def relative(path: Path) -> str:
    return path.resolve().relative_to(config.STORAGE_PATH.resolve()).as_posix()


def resolve(stored: str) -> Path:
    """Absolute path of a stored relative path; refuses anything outside STORAGE_PATH."""
    root = config.STORAGE_PATH.resolve()
    path = (root / stored).resolve()
    if root not in path.parents:
        raise HTTPException(404, "Stored file not found")
    return path


def save_upload(upload: UploadFile, dest_dir: Path, stem: str, allowed: set[str]) -> tuple[Path, str]:
    """Stream an upload to <dest_dir>/<stem>.<ext>.part with a size limit. Returns (temp path, sha256).
    The caller renames the .part file once processing has succeeded."""
    ext = Path(upload.filename or "").suffix.lower()
    if ext not in allowed:
        raise HTTPException(422, f"Unsupported file type '{ext or '?'}'; allowed: {sorted(allowed)}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    tmp = dest_dir / f"{stem}{ext}.part"
    limit = config.MAX_UPLOAD_MB * 1024 * 1024
    digest, size = hashlib.sha256(), 0
    with tmp.open("wb") as out:
        while chunk := upload.file.read(CHUNK):
            size += len(chunk)
            if size > limit:
                out.close()
                tmp.unlink(missing_ok=True)
                raise HTTPException(413, f"File exceeds the {config.MAX_UPLOAD_MB} MB upload limit")
            digest.update(chunk)
            out.write(chunk)
    if size == 0:
        tmp.unlink(missing_ok=True)
        raise HTTPException(422, "Uploaded file is empty")
    return tmp, digest.hexdigest()


def commit_upload(tmp: Path, stem: str) -> Path:
    """Replace any previous <stem>.* file with the finished upload."""
    for old in tmp.parent.glob(f"{stem}.*"):
        if old != tmp and old.suffix != ".part":
            old.unlink()
    final = tmp.with_name(tmp.name.removesuffix(".part"))
    shutil.move(tmp, final)
    return final


def candidate_dir(candidate_id) -> Path:
    return config.STORAGE_PATH / "candidates" / str(candidate_id)


def erase_candidate_files(candidate_id) -> int:
    """Delete every stored file of a candidate (CV, recording, unfinished uploads). Returns the count.
    Raises OSError if anything is left behind, so the caller never reports a partial erasure as done."""
    root = candidate_dir(candidate_id)
    if not root.exists():
        return 0
    count = sum(1 for f in root.rglob("*") if f.is_file())
    shutil.rmtree(root)
    if root.exists():
        raise OSError(f"Candidate files could not be fully deleted: {root}")
    return count

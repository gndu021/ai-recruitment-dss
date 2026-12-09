"""Reviewer study administration (R9 review time, R10 inter-rater agreement). For the facilitator.

Usage (from /backend):
    python -m app.trial load-candidates [--ids CV-001 CV-011 ...]   # IE dataset v2 interviews -> CAND-9xxx
    python -m app.trial plan --participants p01 p02 p03 p04 --candidates CAND-9001 CAND-9011 CAND-9031 CAND-9036
    python -m app.trial status
    python -m app.trial reset --participants p01 --yes               # delete those participants' sessions

load-candidates adds the synthetic IE dataset v2 candidates that have an interview recording: CV
text parsed with the default rule-based extractor, the recording copied to storage, and the
interview analysed from the cached Whisper response (no API call, no cost). Codes are CAND-9 plus
the dataset number (CV-011 -> CAND-9011), so the command can be re-run safely.

plan assigns every participant every listed candidate, half with the tool (assisted) and half
without (unassisted). Candidates are split into set X (first half) and set Y; participants rotate
through four counterbalanced groups, so each set is reviewed in both conditions and both orders:
    G1: X assisted, then Y unassisted     G2: Y unassisted, then X assisted
    G3: X unassisted, then Y assisted     G4: Y assisted, then X unassisted
Participants need hr_reviewer accounts (`python -m app.users create p01 --role hr_reviewer`).
"""
import argparse
import json
import shutil
import sys

from sqlalchemy import select

from . import audit, config, storage
from .database import SessionLocal
from .db_migrate import upgrade_to_head
from .models import (Candidate, CandidateStatus, ExtractedProfile, InterviewAnalysis, RubricConfig, TrialSession,
                     User, UserRole)  # noqa: F401 - RubricConfig used in type hints
from .modules.cv_parser import parse_cv, verify_snippets
from .modules.interview_analyzer import analyze_segments, whisper_to_segments

V2 = config.SAMPLE_DATA / "ie_dataset_v2"
ACTOR = {"actor": "trial-admin", "actor_role": "facilitator"}
GROUPS = (
    (("X", "assisted"), ("Y", "unassisted")),
    (("Y", "unassisted"), ("X", "assisted")),
    (("X", "unassisted"), ("Y", "assisted")),
    (("Y", "assisted"), ("X", "unassisted")),
)


def trial_code(dataset_id: str) -> str:
    """CV-011 -> CAND-9011 (synthetic study candidates, never a real person's code)."""
    return f"CAND-9{int(dataset_id.split('-')[1]):03d}"


def _active_rubric(db) -> RubricConfig:
    """The active scoring model, created from /rubrics exactly as at server start-up if needed."""
    from .seed import sync_rubric_from_file
    return sync_rubric_from_file(db)


def load_candidates(db, ids: list[str] | None = None) -> list[str]:
    manifest = json.loads((V2 / "interviews" / "audio" / "manifest.json").read_text(encoding="utf-8"))
    available = sorted(manifest["recordings"])
    ids = ids or available
    unknown = sorted(set(ids) - set(available))
    if unknown:
        sys.exit(f"No interview recording for {unknown}; available: {available}")
    rubric = _active_rubric(db)
    rubric_dict = {"criteria": rubric.criteria, "excluded_criteria": rubric.excluded_criteria}
    created = []
    for dataset_id in ids:
        code = trial_code(dataset_id)
        if db.scalar(select(Candidate).where(Candidate.anonymized_code == code)):
            print(f"{code} ({dataset_id}) already loaded")
            continue
        text = (V2 / "cv_txt" / f"{dataset_id}.txt").read_text(encoding="utf-8")
        profile = parse_cv(text)
        problems = verify_snippets(profile, text)
        if problems:
            sys.exit(f"{dataset_id}: ungrounded snippets {problems[:3]}")
        raw = json.loads((V2 / "interviews" / "asr" / config.OPENAI_STT_MODEL / f"{dataset_id}.json")
                         .read_text(encoding="utf-8"))
        candidate = Candidate(anonymized_code=code, consent_verified=True, cv_text=text,
                              status=CandidateStatus.parsed)
        db.add(candidate)
        db.flush()
        cv_folder, iv_folder = storage.cv_dir(candidate.id), storage.interview_dir(candidate.id)
        cv_folder.mkdir(parents=True, exist_ok=True)
        iv_folder.mkdir(parents=True, exist_ok=True)
        pdf = V2 / "cv_pdf" / f"{dataset_id}.pdf"
        if pdf.exists():
            shutil.copyfile(pdf, cv_folder / "cv.pdf")
            candidate.cv_file_path = storage.relative(cv_folder / "cv.pdf")
        recording = iv_folder / "recording.mp3"
        shutil.copyfile(V2 / "interviews" / "audio" / f"{dataset_id}.mp3", recording)
        (iv_folder / "whisper_response.json").write_text(json.dumps(raw, ensure_ascii=False) + "\n", encoding="utf-8")
        candidate.interview_media_path = storage.relative(recording)
        candidate.extracted_profile = ExtractedProfile(**profile)
        analysis = analyze_segments(whisper_to_segments(raw), rubric_dict)
        candidate.interview_analysis = InterviewAnalysis(transcript_segments=analysis["transcript_segments"],
                                                         rubric_observations=analysis["rubric_observations"])
        db.flush()
        audit.record(db, entity_type="candidate", entity_id=candidate.id, action="candidate_created", **ACTOR,
                     after={"anonymized_code": code, "consent_verified": True,
                            "source": f"synthetic IE dataset v2 {dataset_id} (reviewer study)"})
        audit.record(db, entity_type="extracted_profile", entity_id=candidate.extracted_profile.id,
                     action="cv_parsed", **ACTOR, after={"source": "dataset", "extractor": profile["extractor"],
                                                         "section_status": profile["section_status"],
                                                         "warnings": [w["code"] for w in profile["warnings"]],
                                                         "characters": len(text)})
        audit.record(db, entity_type="interview_analysis", entity_id=candidate.interview_analysis.id,
                     action="interview_analyzed", **ACTOR,
                     after={"source": "recording", "stt_cache": True, "stt_model": raw.get("model"),
                            "segments": len(analysis["transcript_segments"]),
                            "segments_flagged": sum(bool(s.get("uncertainty_reasons"))
                                                    for s in analysis["transcript_segments"]),
                            "observations": len(analysis["rubric_observations"]), "model_version": rubric.version})
        created.append(code)
        print(f"{code} <- {dataset_id}")
    db.commit()
    return created


def plan(db, participants: list[str], codes: list[str]) -> list[TrialSession]:
    if len(codes) < 2 or len(codes) % 2:
        sys.exit("Give an even number of candidates (at least 2): half assisted, half unassisted")
    if len(set(codes)) != len(codes) or len(set(participants)) != len(participants):
        sys.exit("Participants and candidates must not repeat")
    users = []
    for name in participants:
        u = db.scalar(select(User).where(User.username == name))
        if u is None or not u.is_active or u.role != UserRole.hr_reviewer:
            sys.exit(f"{name}: needs an active hr_reviewer account (python -m app.users create {name} --role hr_reviewer)")
        if db.scalar(select(TrialSession).where(TrialSession.participant_id == u.id).limit(1)):
            sys.exit(f"{name} already has trial sessions; use `reset` first")
        users.append(u)
    candidates = []
    for code in codes:
        c = db.scalar(select(Candidate).where(Candidate.anonymized_code == code))
        if c is None or c.status == CandidateStatus.erased or not c.cv_text or not c.interview_media_path \
                or c.interview_analysis is None:
            sys.exit(f"{code}: candidate with CV text, recording and interview analysis required (load-candidates)")
        candidates.append(c)
    rubric = _active_rubric(db)
    half = len(candidates) // 2
    sets = {"X": candidates[:half], "Y": candidates[half:]}
    sessions = []
    for i, user in enumerate(users):
        position = 1
        for set_name, condition in GROUPS[i % len(GROUPS)]:
            block = sets[set_name]
            shift = i % len(block)                       # vary the order of candidates inside a block
            for c in block[shift:] + block[:shift]:
                s = TrialSession(participant_id=user.id, candidate_id=c.id, rubric_id=rubric.id,
                                 condition=condition, position=position)
                db.add(s)
                sessions.append(s)
                position += 1
    db.flush()
    audit.record(db, entity_type="trial_plan", entity_id=rubric.id, action="trial_planned", **ACTOR,
                 after={"participants": participants, "candidates": codes, "sessions": len(sessions),
                        "model_version": rubric.version})
    db.commit()
    return sessions


def reset(db, participants: list[str]) -> int:
    removed = 0
    for name in participants:
        u = db.scalar(select(User).where(User.username == name))
        if u is None:
            continue
        for s in db.scalars(select(TrialSession).where(TrialSession.participant_id == u.id)):
            db.delete(s)
            removed += 1
    audit.record(db, entity_type="trial_plan", entity_id="reset", action="trial_reset", **ACTOR,
                 after={"participants": participants, "sessions_removed": removed})
    db.commit()
    return removed


def print_status(db) -> None:
    rows = sorted(db.scalars(select(TrialSession)).all(), key=lambda s: (s.participant.username, s.position))
    if not rows:
        print("No trial sessions planned")
        return
    print(f"{'participant':12} {'#':>2} {'candidate':10} {'condition':11} {'status':12} {'minutes':>7}")
    for s in rows:
        status = "submitted" if s.submitted_at else "in progress" if s.started_at else "not started"
        minutes = f"{s.duration_sec / 60:.1f}" if s.duration_sec is not None else "-"
        print(f"{s.participant.username:12} {s.position:>2} {s.candidate.anonymized_code:10} {s.condition:11} "
              f"{status:12} {minutes:>7}")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    lc = sub.add_parser("load-candidates")
    lc.add_argument("--ids", nargs="*", help="dataset ids such as CV-001 (default: all 12 with recordings)")
    pl = sub.add_parser("plan")
    pl.add_argument("--participants", nargs="+", required=True)
    pl.add_argument("--candidates", nargs="+", required=True)
    sub.add_parser("status")
    rs = sub.add_parser("reset")
    rs.add_argument("--participants", nargs="+", required=True)
    rs.add_argument("--yes", action="store_true", help="confirm deletion of their sessions and ratings")
    args = ap.parse_args(argv)

    upgrade_to_head()
    with SessionLocal() as db:
        if args.cmd == "load-candidates":
            load_candidates(db, args.ids)
        elif args.cmd == "plan":
            sessions = plan(db, args.participants, args.candidates)
            print(f"Planned {len(sessions)} sessions")
            print_status(db)
        elif args.cmd == "status":
            print_status(db)
        elif args.cmd == "reset":
            if not args.yes:
                sys.exit("Add --yes to delete these participants' sessions and ratings")
            print(f"Removed {reset(db, args.participants)} sessions")


if __name__ == "__main__":
    main()

"""Startup data: active rubric from /rubrics JSON, plus synthetic sample candidates for dev."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit, config
from .models import (Candidate, CandidateStatus, ExtractedProfile, InterviewAnalysis, JobRole,
                     RubricConfig)
from .modules.cv_parser import parse_cv, verify_snippets
from .modules.interview_analyzer import analyze_interview
from .modules.scoring_engine import flatten_criteria, load_scoring_model


def sync_rubric_from_file(db: Session) -> RubricConfig:
    """Activate the scoring model files' version the first time it is seen.

    /rubrics/scoring_model.json (+ its component rubrics) is the IE-owned source of truth;
    bumping its "version" creates and activates a new RubricConfig row (old rows are kept).
    A version that is already stored is not re-activated, so weight changes made through
    PUT /rubrics/active (versions "<file version>+w<n>") survive restarts.
    """
    definition = load_scoring_model(config.SCORING_MODEL_PATH)
    active = db.scalar(select(RubricConfig).where(RubricConfig.is_active.is_(True)))
    known = db.scalar(select(RubricConfig).where(RubricConfig.rubric_key == definition["model_id"],
                                                 RubricConfig.version == definition["version"]))
    if known is not None:
        if active is None:
            known.is_active = True
            db.commit()
        return active or known

    role = db.scalar(select(JobRole).where(JobRole.title == definition["role"]))
    if role is None:
        role = JobRole(title=definition["role"])
        db.add(role)
    if active:
        active.is_active = False
    rubric = RubricConfig(job_role=role, rubric_key=definition["model_id"], version=definition["version"],
                          criteria=flatten_criteria(definition), components=definition["components"],
                          excluded_criteria=definition["excluded_criteria"],
                          governance=definition["governance"], approved_by=definition["owner"],
                          is_active=True)
    db.add(rubric)
    db.flush()
    audit.record(db, entity_type="rubric", entity_id=rubric.id, action="rubric_activated_from_file",
                 before={"version": active.version} if active else None,
                 after={"rubric_key": rubric.rubric_key, "version": rubric.version})
    db.commit()
    return rubric


def seed_sample_candidates(db: Session, rubric: RubricConfig) -> None:
    if db.scalar(select(Candidate).limit(1)):
        return
    transcript = (config.SAMPLE_DATA / "interviews" / "interview_01.txt").read_text(encoding="utf-8")
    rubric_dict = {"criteria": rubric.criteria, "excluded_criteria": rubric.excluded_criteria}
    for i, path in enumerate(sorted((config.SAMPLE_DATA / "cvs").glob("*.txt")), start=1):
        text = path.read_text(encoding="utf-8")
        profile = parse_cv(text)
        problems = verify_snippets(profile, text)
        if problems:
            raise RuntimeError(f"Sample CV {path.name} failed snippet verification: {problems}")
        candidate = Candidate(anonymized_code=f"CAND-{i:03d}", consent_verified=True,
                              cv_file_path=str(path.relative_to(config.ROOT)), cv_text=text,
                              status=CandidateStatus.parsed)
        candidate.extracted_profile = ExtractedProfile(**profile)
        if i == 1:
            analysis = analyze_interview(transcript, rubric_dict)
            candidate.interview_analysis = InterviewAnalysis(
                transcript_segments=analysis["transcript_segments"],
                rubric_observations=analysis["rubric_observations"])
        db.add(candidate)
    db.commit()

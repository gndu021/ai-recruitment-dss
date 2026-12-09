import json
import mimetypes

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import audit, config, storage
from ...auth import reader, reviewer
from ...database import get_db
from ...models import (AuditLog, Candidate, CandidateStatus, EvaluationScore, ExtractedProfile, InterviewAnalysis, RubricConfig,
                       TrialSession,
                       User, utcnow)
from ...modules.cv_parser import LlmExtractionError, extract_cv_llm, extract_pdf_text, parse_cv, verify_snippets
from ...modules.interview_analyzer import (AudioError, SttError, analyze_interview, analyze_segments,
                                           transcribe)
from ...schemas.audit import AuditLogRead
from ...schemas.candidate import (CandidateCreate, CandidateDetail, CandidateErase, CandidateRead, CandidateSummary,
                                  ErasureReceipt)
from ...schemas.evaluation import EvaluationRead, OverrideRequest, ScoreRequest
from ..deps import get_active_rubric, get_candidate, get_writable_candidate
from .scoring import component_payload, rating_value, run_engine, stored_ratings

router = APIRouter()


def _final_status(components: list[dict], complete: bool) -> str:
    if complete:
        return "complete"
    missing = any(c["status"] == "missing" and c["required_for_final"] for c in components)
    return "missing_component" if missing else "incomplete"


def _evaluation_read(ev: EvaluationScore) -> EvaluationRead:
    components = [{**summary, "criterion_scores": [c for c in ev.criterion_scores
                                                   if c["component_id"] == summary["component_id"]]}
                  for summary in ev.component_scores]
    return EvaluationRead(
        candidate_id=ev.candidate_id, rubric_id=ev.rubric_id, model_version=ev.rubric.version,
        total_indicative_score=ev.total_indicative_score, final_status=_final_status(components, ev.complete),
        complete=ev.complete,
        missing_components=[c["component_id"] for c in components
                            if c["status"] == "missing" and c["required_for_final"]],
        components=components, reviewer_override_reason=ev.reviewer_override_reason, updated_at=ev.updated_at)


def _actor(user: User) -> dict:
    return {"actor": user.username, "actor_role": user.role.value}


def _record_absences(db: Session, ev: EvaluationScore, components: list[dict], previous: dict, user: User,
                     model_version: str, reason: str | None = None) -> list[str]:
    """One audit row per criterion newly confirmed absent by the reviewer. Returns all confirmed ids."""
    confirmed = []
    for comp in components:
        for c in comp["criterion_scores"]:
            if c["status"] != "confirmed_absent":
                continue
            path = f"{c['component_id']}.{c['criterion_id']}"
            confirmed.append(path)
            old = previous.get((c["component_id"], c["criterion_id"]))
            if old and old.get("status") == "confirmed_absent":
                continue
            audit.record(db, entity_type="evaluation", entity_id=ev.id, action="absence_confirmed", reason=reason,
                         before={"criterion": path, "score": rating_value(old) if old else None},
                         after={"criterion": path, "score": c["human_final_score"],
                                "rule_status": c.get("absence_rule_status"), "model_version": model_version},
                         **_actor(user))
    return confirmed


def _latest_evaluation(candidate: Candidate) -> EvaluationScore | None:
    return max(candidate.evaluations, key=lambda e: e.updated_at, default=None)


def _summary(candidate: Candidate) -> CandidateSummary:
    row = CandidateSummary.model_validate(candidate)
    profile, interview = candidate.extracted_profile, candidate.interview_analysis
    row.has_cv = profile is not None
    row.has_interview = interview is not None
    row.warning_count = len(profile.warnings) if profile else 0
    row.interview_checks = sum(bool(s.get("uncertainty_reasons")) for s in interview.transcript_segments) \
        if interview else 0
    ev = _latest_evaluation(candidate)
    if ev is not None:
        scores = {c["component_id"]: c["score"] for c in ev.component_scores}
        components = [{**c, "criterion_scores": []} for c in ev.component_scores]
        row.cv_score, row.interview_score = scores.get("cv"), scores.get("interview")
        row.total_indicative_score = ev.total_indicative_score
        row.final_status = _final_status(components, ev.complete)
        row.model_version = ev.rubric.version
    return row


@router.get("", response_model=list[CandidateSummary])
def list_candidates(db: Session = Depends(get_db), _: User | None = Depends(reader)):
    """Candidates by anonymised code with their latest score summary. No ranking or decision."""
    return [_summary(c) for c in db.scalars(select(Candidate).order_by(Candidate.anonymized_code))]


@router.post("", response_model=CandidateRead, status_code=201)
def create_candidate(body: CandidateCreate, db: Session = Depends(get_db), user: User = Depends(reviewer)):
    code = body.anonymized_code
    if code is None:
        code = f"CAND-{(db.scalar(select(func.count(Candidate.id))) or 0) + 1:03d}"
    if db.scalar(select(Candidate).where(Candidate.anonymized_code == code)):
        raise HTTPException(409, f"anonymized_code {code} already exists")
    candidate = Candidate(anonymized_code=code, consent_verified=body.consent_verified, cv_text=body.cv_text)
    db.add(candidate)
    db.flush()
    audit.record(db, entity_type="candidate", entity_id=candidate.id, action="candidate_created", **_actor(user),
                 after={"anonymized_code": code, "consent_verified": True})
    db.commit()
    db.refresh(candidate)
    return candidate


@router.get("/{candidate_id}", response_model=CandidateDetail)
def get_candidate_detail(candidate: Candidate = Depends(get_candidate), _: User | None = Depends(reader)):
    detail = CandidateDetail.model_validate(candidate)
    detail.has_interview_media = bool(candidate.interview_media_path)
    ev = _latest_evaluation(candidate)
    detail.evaluation = _evaluation_read(ev) if ev else None
    return detail


@router.get("/{candidate_id}/evaluation", response_model=EvaluationRead)
def get_evaluation(candidate: Candidate = Depends(get_candidate), _: User | None = Depends(reader)):
    ev = _latest_evaluation(candidate)
    if ev is None:
        raise HTTPException(404, "Candidate has not been scored yet")
    return _evaluation_read(ev)


@router.get("/{candidate_id}/history", response_model=list[AuditLogRead])
def candidate_history(candidate: Candidate = Depends(get_candidate), db: Session = Depends(get_db),
                      _: User | None = Depends(reader)):
    """Audit rows about this candidate (record, CV, interview, scores, overrides), newest first.
    Also works after erasure: the erasure row lists the ids of the deleted records."""
    ids = _entity_ids(db, candidate)
    actions = ("candidate_created", "cv_parsed", "interview_analyzed", "score_computed", "score_overridden",
               "absence_confirmed", "candidate_erased")
    return db.scalars(select(AuditLog).where(AuditLog.entity_id.in_(ids), AuditLog.action.in_(actions))
                      .order_by(AuditLog.created_at.desc())).all()


def _entity_ids(db: Session, candidate: Candidate) -> set[str]:
    """Ids of every record that is or was about this candidate (current rows plus erased ones)."""
    ids = {str(candidate.id)} | {str(e.id) for e in candidate.evaluations}
    if candidate.extracted_profile:
        ids.add(str(candidate.extracted_profile.id))
    if candidate.interview_analysis:
        ids.add(str(candidate.interview_analysis.id))
    for row in db.scalars(select(AuditLog).where(AuditLog.entity_id == str(candidate.id),
                                                 AuditLog.action == "candidate_erased")):
        ids |= set((row.after or {}).get("erased_entity_ids", []))
    return ids


KEPT_AFTER_ERASURE = [
    "anonymized_code (so the code is never reused)",
    "audit log rows (actions, actors, times, reasons, scores; no CV or interview content)",
]


@router.delete("/{candidate_id}", response_model=ErasureReceipt)
def erase_candidate(body: CandidateErase, candidate: Candidate = Depends(get_candidate),
                    db: Session = Depends(get_db), user: User = Depends(reviewer)):
    """Erase a candidate's personal data on request (KVKK art. 7). Irreversible.

    Deletes the stored CV and recording files, the CV text, the extracted profile, the interview
    analysis and all evaluations. The candidate row stays as a tombstone (status `erased`) so the
    anonymised code is never reused and the audit trail stays linked. Requires typing the code
    again and a reason; writes a `candidate_erased` audit row."""
    if candidate.status == CandidateStatus.erased:
        raise HTTPException(410, f"Candidate {candidate.anonymized_code} was already erased")
    if body.anonymized_code != candidate.anonymized_code:
        raise HTTPException(422, "anonymized_code does not match this candidate; erasure not confirmed")

    trials = db.scalars(select(TrialSession).where(TrialSession.candidate_id == candidate.id)).all()
    entity_ids = sorted((_entity_ids(db, candidate) - {str(candidate.id)}) | {str(t.id) for t in trials})
    removed = {
        "trial_sessions": len(trials),
        "cv_text_characters": len(candidate.cv_text or ""),
        "extracted_profiles": int(candidate.extracted_profile is not None),
        "interview_analyses": int(candidate.interview_analysis is not None),
        "evaluations": len(candidate.evaluations),
    }
    try:
        removed["files"] = storage.erase_candidate_files(candidate.id)
    except OSError as e:
        raise HTTPException(500, f"Erasure stopped: {e}. Database records were not changed; some files may "
                                 "already be deleted. Try again.")

    before_status = candidate.status.value
    candidate.extracted_profile = None
    candidate.interview_analysis = None
    candidate.evaluations.clear()
    for t in trials:
        db.delete(t)
    candidate.cv_text = None
    candidate.cv_file_path = None
    candidate.interview_media_path = None
    candidate.status = CandidateStatus.erased
    candidate.erased_at = utcnow()
    audit.record(db, entity_type="candidate", entity_id=candidate.id, action="candidate_erased", reason=body.reason,
                 before={"status": before_status}, **_actor(user),
                 after={"anonymized_code": candidate.anonymized_code, "erased_at": candidate.erased_at.isoformat(),
                        "removed": removed, "erased_entity_ids": entity_ids})
    db.commit()
    return ErasureReceipt(anonymized_code=candidate.anonymized_code, erased_at=candidate.erased_at,
                          removed=removed, kept=KEPT_AFTER_ERASURE)


def _cv_text_from_file(path) -> str:
    if path.name.removesuffix(".part").lower().endswith(".pdf"):
        try:
            return extract_pdf_text(path)
        except Exception as e:  # pdfplumber raises several types for damaged files
            raise HTTPException(422, f"Could not read the PDF: {e}") from e
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        raise HTTPException(422, "Text CV must be UTF-8 encoded") from e


def _extract(text: str, extractor: str) -> tuple[dict, dict]:
    """Run the chosen extractor. The LLM extractor falls back to the rule-based one when the
    API is unavailable; the reason is returned for the audit log."""
    if extractor == "llm":
        try:
            profile, meta = extract_cv_llm(text, api_key=config.OPENAI_API_KEY, model=config.OPENAI_LLM_MODEL)
            return profile, {"model": meta["model"], "prompt_version": meta["prompt_version"],
                             "rejected_items": len(meta["rejected"]), "usage": meta.get("usage")}
        except LlmExtractionError as e:
            return parse_cv(text), {"fallback_from": "llm", "error": str(e)[:300]}
    return parse_cv(text), {}


@router.post("/{candidate_id}/parse-cv", response_model=CandidateDetail)
def parse_cv_endpoint(file: UploadFile | None = File(None), cv_text: str | None = Form(None),
                      extractor: str | None = Form(None),
                      candidate: Candidate = Depends(get_writable_candidate), db: Session = Depends(get_db),
                      user: User = Depends(reviewer)):
    """multipart/form-data with either `file` (PDF or UTF-8 TXT) or `cv_text`, optional
    `extractor` ("rule_based" | "llm", default CV_EXTRACTOR). Text is extracted locally
    (column-aware for PDFs); the LLM only sees a minimised copy (contact data, age, GPA masked).
    Every snippet is verified against the raw text before anything is stored. Replaces any
    previous profile."""
    if (file is None) == (not cv_text):
        raise HTTPException(422, "Send exactly one of `file` (PDF/TXT) or `cv_text`")
    extractor = extractor or config.CV_EXTRACTOR
    if extractor not in ("rule_based", "llm"):
        raise HTTPException(422, "extractor must be 'rule_based' or 'llm'")
    if not candidate.consent_verified:
        raise HTTPException(403, "consent_verified is required before processing a CV")

    sha256 = tmp = None
    if file is not None:
        tmp, sha256 = storage.save_upload(file, storage.cv_dir(candidate.id), "cv", storage.CV_EXTENSIONS)
        try:
            text = _cv_text_from_file(tmp)
        except HTTPException:
            tmp.unlink(missing_ok=True)
            raise
    else:
        text = cv_text
    if not text.strip():
        if tmp:
            tmp.unlink(missing_ok=True)
        raise HTTPException(422, "No text found in the CV (scanned image PDFs need OCR, which is not supported)")

    profile, extraction_meta = _extract(text, extractor)
    problems = verify_snippets(profile, text)
    if problems:   # never store ungrounded evidence (project_guide.md 2.2 rule 4)
        if tmp:
            tmp.unlink(missing_ok=True)
        raise HTTPException(500, f"Extractor returned ungrounded snippets: {problems[:5]}")
    if tmp:
        candidate.cv_file_path = storage.relative(storage.commit_upload(tmp, "cv"))
    candidate.cv_text = text
    if candidate.status == CandidateStatus.uploaded:
        candidate.status = CandidateStatus.parsed

    before = None
    if candidate.extracted_profile is not None:
        before = {"extractor": candidate.extracted_profile.extractor,
                  "section_status": candidate.extracted_profile.section_status}
        db.delete(candidate.extracted_profile)
        db.flush()
    candidate.extracted_profile = ExtractedProfile(**profile)
    db.flush()
    audit.record(db, entity_type="extracted_profile", entity_id=candidate.extracted_profile.id, action="cv_parsed",
                 before=before, **_actor(user), after={
                     "source": "file" if file is not None else "text", "file_sha256": sha256,
                     "extractor": profile["extractor"], "section_status": profile["section_status"],
                     "warnings": [w["code"] for w in profile["warnings"]], "characters": len(text),
                     "requested_extractor": extractor, **extraction_meta})
    db.commit()
    db.refresh(candidate)
    return get_candidate_detail(candidate)


def _run_stt(media_path) -> tuple[list[dict], dict]:
    try:
        return transcribe(media_path, api_key=config.OPENAI_API_KEY, model=config.OPENAI_STT_MODEL,
                          language=config.STT_LANGUAGE, prompt=config.STT_VOCABULARY_PROMPT)
    except AudioError as e:
        raise HTTPException(422, f"Could not read the recording: {e}") from e
    except SttError as e:
        if not config.OPENAI_API_KEY:
            raise HTTPException(503, "Speech-to-text is not configured (OPENAI_API_KEY missing)") from e
        raise HTTPException(502, str(e)) from e


@router.post("/{candidate_id}/analyze-interview", response_model=CandidateDetail)
def analyze_interview_endpoint(file: UploadFile | None = File(None), transcript_text: str | None = Form(None),
                               candidate: Candidate = Depends(get_writable_candidate),
                               rubric: RubricConfig = Depends(get_active_rubric), db: Session = Depends(get_db),
                               user: User = Depends(reviewer)):
    """multipart/form-data with either `file` (audio/video recording) or `transcript_text`
    ('[HH:MM:SS] Speaker: text' lines). Recording: stored under STORAGE_PATH, ffmpeg -> 16 kHz mono
    mp3 -> Whisper -> speaker turns -> rubric observations. Replaces any previous analysis."""
    if (file is None) == (not transcript_text):
        raise HTTPException(422, "Send exactly one of `file` (recording) or `transcript_text`")
    if not candidate.consent_verified:
        raise HTTPException(403, "consent_verified is required before processing interview media")
    rubric_dict = {"criteria": rubric.criteria, "excluded_criteria": rubric.excluded_criteria}

    media_sha256 = stt_model = None
    if file is not None:
        folder = storage.interview_dir(candidate.id)
        tmp, media_sha256 = storage.save_upload(file, folder, "recording", storage.INTERVIEW_MEDIA_EXTENSIONS)
        try:
            segments, raw = _run_stt(tmp)
        except HTTPException:
            tmp.unlink(missing_ok=True)
            raise
        if not segments:
            tmp.unlink(missing_ok=True)
            raise HTTPException(422, "No speech was recognised in the recording")
        final = storage.commit_upload(tmp, "recording")
        (folder / "whisper_response.json").write_text(json.dumps(raw, ensure_ascii=False) + "\n", encoding="utf-8")
        candidate.interview_media_path = storage.relative(final)
        stt_model = raw.get("model")
        analysis = analyze_segments(segments, rubric_dict)
    else:
        analysis = analyze_interview(transcript_text, rubric_dict)
        if not analysis["transcript_segments"]:
            raise HTTPException(422, "No '[HH:MM:SS] Speaker: text' lines found in transcript_text")

    previous = candidate.interview_analysis
    before = ({"segments": len(previous.transcript_segments), "observations": len(previous.rubric_observations)}
              if previous else None)
    if previous is None:
        previous = candidate.interview_analysis = InterviewAnalysis()
    previous.transcript_segments = analysis["transcript_segments"]
    previous.rubric_observations = analysis["rubric_observations"]
    db.flush()
    segments = analysis["transcript_segments"]
    audit.record(db, entity_type="interview_analysis", entity_id=previous.id, action="interview_analyzed",
                 before=before, **_actor(user), after={
                     "source": "recording" if file is not None else "transcript", "media_sha256": media_sha256,
                     "stt_model": stt_model, "segments": len(segments),
                     "observations": len(analysis["rubric_observations"]),
                     "segments_flagged": sum(bool(s.get("uncertainty_reasons")) for s in segments),
                     "model_version": rubric.version})
    db.commit()
    db.refresh(candidate)
    return get_candidate_detail(candidate)


@router.get("/{candidate_id}/interview-media")
def interview_media(candidate: Candidate = Depends(get_writable_candidate), _: User | None = Depends(reader)):
    """Stored interview recording for playback (evidence timestamps seek into it)."""
    if not candidate.interview_media_path:
        raise HTTPException(404, "No interview recording stored for this candidate")
    path = storage.resolve(candidate.interview_media_path)
    if not path.is_file():
        raise HTTPException(404, "Stored file not found")
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(path, media_type=media_type, filename=f"{candidate.anonymized_code}{path.suffix}",
                        content_disposition_type="inline")


@router.post("/{candidate_id}/score", response_model=EvaluationRead)
def score(body: ScoreRequest, candidate: Candidate = Depends(get_writable_candidate),
          rubric: RubricConfig = Depends(get_active_rubric), db: Session = Depends(get_db),
          user: User = Depends(reviewer)):
    """Run the deterministic two-stage engine on reviewer-confirmed ratings and persist the breakdown.
    Components left out of `ratings` (e.g. no interview yet) are 'missing': no final score."""
    result = run_engine(rubric, body.ratings)

    ev = db.scalar(select(EvaluationScore).where(EvaluationScore.candidate_id == candidate.id,
                                                  EvaluationScore.rubric_id == rubric.id))
    previous = {(c["component_id"], c["criterion_id"]): c for c in ev.criterion_scores} if ev else {}
    previous_ai = {k: c.get("ai_suggested_score") for k, c in previous.items()}
    before = {"total_indicative_score": ev.total_indicative_score} if ev else None
    components = component_payload(result, previous_ai)
    # Keep the last override of a criterion whose score this request leaves unchanged (e.g. when
    # interview ratings are added later); the full history stays in the audit log.
    kept_override = False
    for comp in components:
        for c in comp["criterion_scores"]:
            old = previous.get((c["component_id"], c["criterion_id"]))
            if old and old.get("override") and rating_value(old) == rating_value(c):
                c["override"] = old["override"]
                kept_override = True
    if ev is None:
        ev = EvaluationScore(candidate_id=candidate.id, rubric_id=rubric.id)
        db.add(ev)
    ev.criterion_scores = [c for comp in components for c in comp["criterion_scores"]]
    ev.component_scores = [{k: v for k, v in comp.items() if k != "criterion_scores"} for comp in components]
    ev.total_indicative_score = result["total_indicative_score"]
    ev.complete = result["complete"]
    candidate.status = CandidateStatus.reviewed if kept_override else CandidateStatus.scored
    db.flush()
    confirmed = _record_absences(db, ev, components, previous, user, rubric.version)
    audit.record(db, entity_type="evaluation", entity_id=ev.id, action="score_computed", before=before,
                 **_actor(user),
                 after={"total_indicative_score": ev.total_indicative_score, "final_status": result["final_status"],
                        "component_scores": {c["component_id"]: c["score"] for c in components},
                        "confirmed_absent": confirmed, "model_version": rubric.version})
    db.commit()
    db.refresh(ev)
    return _evaluation_read(ev)


@router.patch("/{candidate_id}/override", response_model=EvaluationRead)
def override(body: OverrideRequest, candidate: Candidate = Depends(get_writable_candidate),
             rubric: RubricConfig = Depends(get_active_rubric), db: Session = Depends(get_db),
             user: User = Depends(reviewer)):
    """Reviewer changes one criterion score (null = not_verified, "confirmed_absent" = section
    confirmed absent in the CV where the rubric allows it) with a mandatory reason.
    The deterministic engine recomputes component and final scores; who, when, why and the
    previous value are stored on the criterion and in the audit log."""
    ev = db.scalar(select(EvaluationScore).where(EvaluationScore.candidate_id == candidate.id,
                                                  EvaluationScore.rubric_id == rubric.id))
    if ev is None:
        raise HTTPException(409, "Candidate has not been scored under the active scoring model; POST /score first")
    stored = {(c["component_id"], c["criterion_id"]): c for c in ev.criterion_scores}
    key = (body.component_id, body.criterion_id)
    if key not in stored:
        raise HTTPException(422, f"Unknown criterion '{body.criterion_id}' for component '{body.component_id}'")
    previous = rating_value(stored[key])
    if previous == body.human_final_score:
        raise HTTPException(422, "New score equals the current score; nothing to override")

    ratings = stored_ratings(ev, include={body.component_id})
    ratings[body.component_id][body.criterion_id]["score"] = body.human_final_score
    result = run_engine(rubric, ratings)

    components = component_payload(result, {k: c.get("ai_suggested_score") for k, c in stored.items()})
    for comp in components:
        for c in comp["criterion_scores"]:
            k = (c["component_id"], c["criterion_id"])
            c["override"] = stored[k].get("override")
            if k == key:
                c["override"] = {"previous_score": previous, "by": user.username, "role": user.role.value,
                                 "reason": body.reason, "at": utcnow().isoformat()}
    before = {"criterion": f"{body.component_id}.{body.criterion_id}", "score": previous,
              "total_indicative_score": ev.total_indicative_score}
    ev.criterion_scores = [c for comp in components for c in comp["criterion_scores"]]
    ev.component_scores = [{k: v for k, v in comp.items() if k != "criterion_scores"} for comp in components]
    ev.total_indicative_score = result["total_indicative_score"]
    ev.complete = result["complete"]
    ev.reviewer_override_reason = body.reason
    candidate.status = CandidateStatus.reviewed
    db.flush()
    _record_absences(db, ev, components, stored, user, rubric.version, reason=body.reason)
    audit.record(db, entity_type="evaluation", entity_id=ev.id, action="score_overridden", reason=body.reason,
                 before=before, **_actor(user),
                 after={"criterion": before["criterion"], "score": body.human_final_score,
                        "total_indicative_score": ev.total_indicative_score, "final_status": result["final_status"],
                        "model_version": rubric.version})
    db.commit()
    db.refresh(ev)
    return _evaluation_read(ev)

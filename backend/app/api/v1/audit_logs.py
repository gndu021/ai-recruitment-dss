import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...auth import any_staff
from ...database import get_db
from ...models import AuditLog, Candidate, EvaluationScore, ExtractedProfile, InterviewAnalysis
from ...schemas.audit import AuditActor, AuditLogRead

router = APIRouter()

# entity_type -> model whose candidate the row is about (resolved to the anonymised code)
CANDIDATE_ENTITIES = {"extracted_profile": ExtractedProfile, "interview_analysis": InterviewAnalysis,
                      "evaluation": EvaluationScore}


def _candidate_codes(db: Session, rows: list[AuditLog]) -> dict[str, str]:
    """entity_id -> CAND-xxx for rows about a candidate (no names: codes only)."""
    codes: dict[str, str] = {}
    ids = {r.entity_id for r in rows if r.entity_type == "candidate"}
    for c in db.scalars(select(Candidate).where(Candidate.id.in_(_uuids(ids)))):
        codes[str(c.id)] = c.anonymized_code
    for entity_type, model in CANDIDATE_ENTITIES.items():
        ids = {r.entity_id for r in rows if r.entity_type == entity_type}
        if ids:
            for obj in db.scalars(select(model).where(model.id.in_(_uuids(ids)))):
                codes[str(obj.id)] = obj.candidate.anonymized_code
    # Records deleted by a candidate erasure: the erasure row lists their ids.
    if any(r.entity_id not in codes for r in rows if r.entity_type in CANDIDATE_ENTITIES):
        for row in db.scalars(select(AuditLog).where(AuditLog.action == "candidate_erased")):
            for eid in (row.after or {}).get("erased_entity_ids", []):
                codes.setdefault(eid, (row.after or {}).get("anonymized_code"))
    return codes


def _uuids(ids):
    out = []
    for i in ids:
        try:
            out.append(uuid.UUID(i))
        except ValueError:
            pass
    return out


@router.get("", response_model=list[AuditLogRead])
def list_audit_logs(entity_type: str | None = None, entity_id: str | None = None, action: str | None = None,
                    actor: str | None = None, date_from: date | None = None, date_to: date | None = None,
                    limit: int = Query(200, ge=1, le=1000),
                    db: Session = Depends(get_db), _=Depends(any_staff)):
    """Who changed what, when and why (newest first). Staff only. Dates are inclusive (UTC)."""
    q = select(AuditLog)
    for column, value in ((AuditLog.entity_type, entity_type), (AuditLog.entity_id, entity_id),
                          (AuditLog.action, action), (AuditLog.actor, actor)):
        if value is not None:
            q = q.where(column == value)
    if date_from:
        q = q.where(AuditLog.created_at >= datetime.combine(date_from, time.min, tzinfo=timezone.utc))
    if date_to:
        q = q.where(AuditLog.created_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=timezone.utc))
    rows = db.scalars(q.order_by(AuditLog.created_at.desc()).limit(limit)).all()
    codes = _candidate_codes(db, rows)
    return [AuditLogRead.model_validate(r).model_copy(update={"candidate_code": codes.get(r.entity_id)}) for r in rows]


@router.get("/actors", response_model=list[AuditActor])
def list_actors(db: Session = Depends(get_db), _=Depends(any_staff)):
    """Distinct actors in the audit log (for the user filter)."""
    pairs = db.execute(select(AuditLog.actor, AuditLog.actor_role).distinct().order_by(AuditLog.actor)).all()
    seen, out = set(), []
    for actor, role in pairs:
        if actor not in seen:
            seen.add(actor)
            out.append(AuditActor(actor=actor, actor_role=role))
    return out

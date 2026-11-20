"""Audit log helper. Every state change made by a reviewer or the system goes through here."""
from sqlalchemy.orm import Session

from .models import AuditLog

SYSTEM_ACTOR = "system"


def record(db: Session, *, entity_type: str, entity_id, action: str, actor: str = SYSTEM_ACTOR,
           actor_role: str | None = None, reason: str | None = None,
           before: dict | None = None, after: dict | None = None) -> AuditLog:
    entry = AuditLog(entity_type=entity_type, entity_id=str(entity_id), action=action, actor=actor,
                     actor_role=actor_role, reason=reason, before=before, after=after)
    db.add(entry)
    return entry

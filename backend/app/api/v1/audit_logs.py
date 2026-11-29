from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...auth import any_staff
from ...database import get_db
from ...models import AuditLog
from ...schemas.audit import AuditLogRead

router = APIRouter()


@router.get("", response_model=list[AuditLogRead])
def list_audit_logs(entity_type: str | None = None, entity_id: str | None = None, action: str | None = None,
                    actor: str | None = None, limit: int = Query(100, ge=1, le=1000),
                    db: Session = Depends(get_db), _=Depends(any_staff)):
    """Who changed what, when and why (newest first). Staff only."""
    q = select(AuditLog)
    for column, value in ((AuditLog.entity_type, entity_type), (AuditLog.entity_id, entity_id),
                          (AuditLog.action, action), (AuditLog.actor, actor)):
        if value is not None:
            q = q.where(column == value)
    return db.scalars(q.order_by(AuditLog.created_at.desc()).limit(limit)).all()

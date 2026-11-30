from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    entity_type: str
    entity_id: str
    action: str
    actor: str
    actor_role: str | None
    reason: str | None
    before: dict | None
    after: dict | None
    created_at: datetime
    candidate_code: str | None = None       # CAND-xxx when the row is about a candidate


class AuditActor(BaseModel):
    actor: str
    actor_role: str | None

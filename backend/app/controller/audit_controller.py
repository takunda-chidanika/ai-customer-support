"""The audit log. Admins only, read only."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query

from app.repository import audit_repository
from app.security.auth import require_role

router = APIRouter(prefix="/api/audit", tags=["audit"], dependencies=[Depends(require_role("admin"))])


@router.get("")
def audit_log(
    actor_id: int | None = None,
    action: str | None = Query(None, max_length=60),
    entity_type: str | None = Query(None, max_length=30),
    entity_id: str | None = Query(None, max_length=60),
    start: datetime | None = Query(None, alias="from"),
    end: datetime | None = Query(None, alias="to"),
    q: str | None = Query(None, max_length=100),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict:
    return audit_repository.search(
        actor_id=actor_id, action=action, entity_type=entity_type, entity_id=entity_id,
        start=start, end=end, query=q, limit=limit, offset=offset,
    )

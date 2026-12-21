from fastapi import APIRouter, Depends, HTTPException, status
from psycopg.errors import UniqueViolation

from app.dto.dashboard_dtos import EntryCreate, EntryUpdate
from app.repository import knowledge_base_repository
from app.security.auth import require_role
from app.service.audit import audit

router = APIRouter(prefix="/api/knowledge-base", tags=["knowledge-base"])


@router.get("", dependencies=[Depends(require_role("admin", "agent"))])
def knowledge_base() -> list[dict]:
    return knowledge_base_repository.list_all()


@router.put("/{entry_id}")
def update_entry(entry_id: int, update: EntryUpdate, user: dict = Depends(require_role("admin"))) -> dict:
    before = knowledge_base_repository.get_entry(entry_id)
    try:
        entry = knowledge_base_repository.update_entry(entry_id, update.title.strip(), update.content.strip())
    except UniqueViolation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="This section already has an entry with that title"
        ) from None
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entry not found")
    audit(user, "kb.entry_updated", f"Edited \"{entry['title']}\" in {entry['section']}",
          entity_type="kb_entry", entity_id=entry_id, before=before, after=entry)
    return entry


@router.post("", status_code=status.HTTP_201_CREATED)
def create_entry(entry: EntryCreate, user: dict = Depends(require_role("admin"))) -> dict:
    # Only existing sections: the classifier routes emails to a fixed list of sections.
    if entry.section not in knowledge_base_repository.list_sections():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Unknown section")
    try:
        created = knowledge_base_repository.create_entry(
            entry.section, entry.title.strip(), entry.content.strip()
        )
    except UniqueViolation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="This section already has an entry with that title"
        ) from None
    audit(user, "kb.entry_created", f"Added \"{created['title']}\" to {created['section']}",
          entity_type="kb_entry", entity_id=created["id"], after=created)
    return created


@router.delete("/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_entry(entry_id: int, user: dict = Depends(require_role("admin"))) -> None:
    before = knowledge_base_repository.get_entry(entry_id)
    if before is None or not knowledge_base_repository.delete_entry(entry_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entry not found")
    # The old text is kept in the log, so a deleted entry can be put back by hand.
    audit(user, "kb.entry_deleted", f"Deleted \"{before['title']}\" from {before['section']}",
          entity_type="kb_entry", entity_id=entry_id, before=before)

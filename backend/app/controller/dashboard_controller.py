"""Events, tickets and the manual inbox check. Admins and agents."""

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.dto.dashboard_dtos import TicketReply
from app.repository import (
    event_repository,
    message_repository,
    notification_repository,
    ticket_repository,
)
from app.scheduler.inbox_poller import poll_once
from app.security.auth import get_current_user, require_role
from app.service import analytics_service, notification_service, sla_service, ticket_service
from app.service.audit import audit

router = APIRouter(prefix="/api", tags=["dashboard"], dependencies=[Depends(require_role("admin", "agent"))])


@router.get("/events")
def events() -> list[dict]:
    return event_repository.list_events()


@router.get("/tickets")
def tickets() -> list[dict]:
    return sla_service.with_sla(ticket_repository.list_tickets())


@router.get("/tickets/{ticket_id}")
def ticket(ticket_id: int) -> dict:
    found = ticket_repository.get_ticket(ticket_id)
    if found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    return sla_service.detail(found)


@router.post("/tickets/{ticket_id}/reply")
def reply_to_ticket(ticket_id: int, reply: TicketReply, user: dict = Depends(get_current_user)) -> dict:
    """Send a colleague's reply by email in the ticket's thread, then close it (default)."""
    return ticket_service.reply(ticket_id, reply.body, user, close=reply.close)


@router.post("/tickets/{ticket_id}/sync")
def sync_ticket(ticket_id: int) -> dict:
    """Fetch the ticket's Gmail threads and save messages we don't have yet, such as replies
    a colleague sent straight from Gmail. Reads Gmail only."""
    return ticket_service.sync(ticket_id)


@router.post("/tickets/{ticket_id}/close")
def close_ticket(ticket_id: int, user: dict = Depends(get_current_user)) -> dict:
    return ticket_service.close(ticket_id, user)


@router.post("/tickets/{ticket_id}/reopen")
def reopen_ticket(ticket_id: int, user: dict = Depends(get_current_user)) -> dict:
    return ticket_service.reopen(ticket_id, user)


@router.get("/analytics")
def analytics(days: int = Query(30, ge=1, le=365)) -> dict:
    return analytics_service.summary(days)


@router.get("/notifications")
def notifications(user: dict = Depends(get_current_user)) -> dict:
    return notification_service.list_for_user(user["id"])


@router.post("/notifications/seen", status_code=status.HTTP_204_NO_CONTENT)
def notifications_seen(user: dict = Depends(get_current_user)) -> None:
    notification_repository.mark_seen(user["id"])


@router.get("/tickets/{ticket_id}/messages")
def ticket_messages(ticket_id: int) -> list[dict]:
    return message_repository.list_messages(ticket_id)


@router.post("/poll")
def poll(user: dict = Depends(get_current_user)) -> dict:
    """Run one poll now. event_repository.start_event stops it clashing with the poller."""
    count = poll_once()
    audit(user, "inbox.checked", f"Checked the inbox by hand ({count} new)")
    return {"messages": count}

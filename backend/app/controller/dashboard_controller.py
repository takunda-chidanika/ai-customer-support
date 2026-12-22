"""Events, tickets and the manual inbox check. Admins and agents."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status

from app.dto.dashboard_dtos import AssigneeIn, TicketReply
from app.repository import (
    event_repository,
    message_repository,
    notification_repository,
    sms_repository,
    ticket_repository,
    user_repository,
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
def tickets(kind: str = Query("ticket", pattern="^(ticket|enquiry|all)$")) -> list[dict]:
    """Tickets (needed a colleague) by default; kind=enquiry for information-only conversations."""
    return sla_service.with_sla(ticket_repository.list_tickets(kind=None if kind == "all" else kind))


@router.get("/tickets/{ticket_id}")
def ticket(ticket_id: int) -> dict:
    found = ticket_repository.get_ticket(ticket_id)
    if found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    detail = sla_service.detail(found)
    if found.get("channel") == "whatsapp":
        detail["reply_window_open"] = ticket_service.whatsapp_window_open(ticket_id)
    detail["sms"] = sms_repository.for_ticket(ticket_id)
    return detail


@router.post("/tickets/{ticket_id}/reply")
def reply_to_ticket(ticket_id: int, reply: TicketReply, user: dict = Depends(get_current_user)) -> dict:
    """Send a colleague's reply by email in the ticket's thread, then close it (default)."""
    return ticket_service.reply(ticket_id, reply.body, user, close=reply.close)


@router.post("/tickets/{ticket_id}/reply-with-files")
async def reply_with_files(
    ticket_id: int,
    body: str = Form("", max_length=10000),
    close: bool = Form(True),
    files: list[UploadFile] = File(default=[]),
    user: dict = Depends(get_current_user),
) -> dict:
    """The same reply, with up to 5 files (photos, videos, voice notes, PDFs; 16 MB each)."""
    from app.service import attachment_service

    if len(files) > ticket_service.MAX_REPLY_FILES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=f"Attach at most {ticket_service.MAX_REPLY_FILES} files")
    loaded = []
    for upload in files:
        data = await upload.read(attachment_service.max_bytes() + 1)
        if len(data) > attachment_service.max_bytes():
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                                detail=f"{upload.filename}: larger than {attachment_service.settings.media_max_mb} MB")
        loaded.append((data, upload.content_type, upload.filename))
    # Sending talks to Gmail/Twilio: run it off the event loop like the JSON reply.
    from fastapi.concurrency import run_in_threadpool

    return await run_in_threadpool(ticket_service.reply, ticket_id, body, user, close, loaded)


@router.put("/tickets/{ticket_id}/assignee")
def set_assignee(ticket_id: int, body: AssigneeIn, user: dict = Depends(get_current_user)) -> dict:
    return ticket_service.set_assignee(ticket_id, body.user_id, user)


@router.get("/assignees")
def assignees() -> list[dict]:
    """Active colleagues a ticket can be given to, with their workload and presence."""
    from app.service import assignment_service

    rows = user_repository.assignment_candidates("agent") + user_repository.assignment_candidates("admin")
    return [{"id": u["id"], "full_name": u["full_name"], "email": u["email"],
             "open_count": u["open_count"], "online": assignment_service.is_online(u)} for u in rows]


@router.post("/tickets/{ticket_id}/sync")
def sync_ticket(ticket_id: int) -> dict:
    """Fetch the ticket's Gmail threads and save messages we don't have yet, such as replies
    a colleague sent straight from Gmail. Reads Gmail only."""
    return ticket_service.sync(ticket_id)


@router.post("/tickets/{ticket_id}/promote")
def promote_ticket(ticket_id: int, user: dict = Depends(get_current_user)) -> dict:
    """Turn an enquiry into a ticket, so it shows on the Tickets page with its SLA clocks."""
    return ticket_service.promote(ticket_id, user)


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

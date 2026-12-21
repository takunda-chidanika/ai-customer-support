"""What colleagues do with a ticket from the dashboard: reply, close, reopen.

Demo tickets (Gmail thread id starting with "demo-") have no Gmail thread, so every Gmail call
is skipped for them.
"""

import logging
import uuid

from fastapi import HTTPException, status
from googleapiclient.errors import HttpError

from app.client.gmail_client import ESCALATED_LABEL, PROCESSED_LABEL, GmailClient
from app.repository import message_repository, ticket_repository
from app.service import thread_sync_service
from app.service.audit import audit

logger = logging.getLogger(__name__)


def _ticket(ticket_id: int) -> dict:
    ticket = ticket_repository.get_ticket(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    return ticket


def _is_demo(ticket: dict) -> bool:
    return ticket["gmail_thread_id"].startswith("demo-")


def _gmail_error(error: HttpError) -> HTTPException:
    logger.exception("Gmail call failed")
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"Gmail refused the request ({error.status_code}). Nothing was changed.",
    )


def _label_all(gmail: GmailClient, ticket_id: int, remove: bool) -> None:
    """Add or remove needs-human on every Gmail thread of the ticket."""
    for thread_id in ticket_repository.thread_ids(ticket_id):
        if remove:
            gmail.remove_thread_label(thread_id, ESCALATED_LABEL)
        else:
            gmail.add_thread_label(thread_id, ESCALATED_LABEL)


def sync(ticket_id: int) -> dict:
    """Fetch the ticket's Gmail threads and save anything missing (read-only on Gmail)."""
    ticket = _ticket(ticket_id)
    if _is_demo(ticket):
        return {"demo": True, "customer": 0, "gmail": 0}
    try:
        added = thread_sync_service.sync_ticket(GmailClient(), ticket_id)
    except HttpError as error:
        raise _gmail_error(error) from error
    return {"demo": False, **added}


def reply(ticket_id: int, body: str, user: dict, close: bool = True) -> dict:
    """Send a colleague's reply in the ticket's Gmail thread, then close (or mark answered)."""
    ticket = _ticket(ticket_id)
    if ticket["status"] == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Reopen the ticket to reply")
    body = body.strip()
    if _is_demo(ticket):
        message_id, sender = f"demo-reply-{uuid.uuid4().hex[:12]}", "demo"
    else:
        try:
            gmail = GmailClient()
            # Answer in the thread the customer wrote in last (a ticket can span several).
            thread_id = message_repository.latest_customer_thread(ticket_id) or ticket["gmail_thread_id"]
            thread = gmail.get_thread(thread_id)
            customer_message = gmail.latest_customer_message(thread)
            if customer_message is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="No customer message in this thread to reply to",
                )
            sent = gmail.send_reply(customer_message, body)
            # Our sent message must never be picked up by the poller as new work.
            gmail.add_label(sent["id"], PROCESSED_LABEL)
            _label_all(gmail, ticket_id, remove=True)
            message_id, sender = sent["id"], gmail.address
        except HttpError as error:
            raise _gmail_error(error) from error
    message_repository.save_message(ticket_id, message_id, "out", sender, body, sent_by=user["id"],
                                    source="dashboard",
                                    gmail_thread_id=None if _is_demo(ticket) else thread_id)
    if close:
        ticket_repository.close_ticket(ticket_id, user["id"])
    else:
        ticket_repository.set_status(ticket_id, "answered")
    after = _ticket(ticket_id)
    audit(user, "ticket.replied", f"Replied to {ticket['customer_email']} on #{ticket_id}"
          + (" and closed it" if close else ""), entity_type="ticket", entity_id=ticket_id,
          before=ticket, after=after,
          details={"reply_preview": body[:200], "email_sent": not _is_demo(ticket)})
    return after


def close(ticket_id: int, user: dict) -> dict:
    """Close without replying. The bot answers the thread again if the customer writes back."""
    ticket = _ticket(ticket_id)
    if ticket["status"] == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The ticket is already closed")
    if not _is_demo(ticket):
        try:
            _label_all(GmailClient(), ticket_id, remove=True)
        except HttpError as error:
            raise _gmail_error(error) from error
    ticket_repository.close_ticket(ticket_id, user["id"])
    after = _ticket(ticket_id)
    audit(user, "ticket.closed", f"Closed #{ticket_id} without a reply", entity_type="ticket",
          entity_id=ticket_id, before=ticket, after=after)
    return after


def reopen(ticket_id: int, user: dict) -> dict:
    """Back to escalated: the needs-human label returns, so the bot leaves the thread alone."""
    ticket = _ticket(ticket_id)
    if ticket["status"] != "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only closed tickets can be reopened")
    if not _is_demo(ticket):
        try:
            _label_all(GmailClient(), ticket_id, remove=False)
        except HttpError as error:
            raise _gmail_error(error) from error
    ticket_repository.set_status(ticket_id, "escalated")
    after = _ticket(ticket_id)
    audit(user, "ticket.reopened", f"Reopened #{ticket_id}", entity_type="ticket",
          entity_id=ticket_id, before=ticket, after=after)
    return after

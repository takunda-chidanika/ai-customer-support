"""What colleagues do with a ticket from the dashboard: reply, close, reopen.

Demo tickets (Gmail thread id starting with "demo-") have no Gmail thread, so every Gmail call
is skipped for them.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from googleapiclient.errors import HttpError

from app.client.gmail_client import ESCALATED_LABEL, PROCESSED_LABEL, GmailClient
from app.repository import message_repository, sla_repository, ticket_repository, user_repository
from app.client import twilio_client
from app.config.settings import settings
from app.service import assignment_service, attachment_service, sms_service, thread_sync_service
from app.service.audit import audit

logger = logging.getLogger(__name__)


def _ticket(ticket_id: int) -> dict:
    ticket = ticket_repository.get_ticket(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    return ticket


def _is_demo(ticket: dict) -> bool:
    return (ticket.get("gmail_thread_id") or "").startswith("demo-")


def _is_whatsapp(ticket: dict) -> bool:
    return ticket.get("channel") == "whatsapp"


WHATSAPP_WINDOW = timedelta(hours=24)


def whatsapp_window_open(ticket_id: int) -> bool:
    """WhatsApp allows free-form replies only within 24 hours of the customer's last message."""
    last = message_repository.last_customer_message_at(ticket_id)
    return last is not None and datetime.now(UTC) - last < WHATSAPP_WINDOW


def _send_whatsapp(ticket: dict, body: str, user: dict,
                   prepared: list[attachment_service.Prepared] | None = None) -> None:
    if not whatsapp_window_open(ticket["id"]):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="WhatsApp only allows a reply within 24 hours of the customer's last message. "
                   "Ask them to message again, or contact them another way.",
        )
    prepared = prepared or []
    try:
        urls = [attachment_service.public_url(p.storage_path) for p in prepared]
        parts = twilio_client.send_whatsapp(ticket["customer_phone"], body, media_urls=urls)
    except twilio_client.TwilioError as error:
        detail = ("WhatsApp's 24-hour reply window has closed" if error.code == 63016
                  else f"Twilio refused the message: {error}")
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                            detail=f"{detail}. Nothing was sent.") from error
    # Text parts first, then one message per file (send_whatsapp keeps that order).
    text_parts = parts[:len(parts) - len(prepared)]
    file_parts = parts[len(parts) - len(prepared):]
    for part in text_parts:
        message_repository.save_message(
            ticket["id"], part["sid"], "out", settings.twilio_whatsapp_from or "whatsapp",
            part.get("body") or body, sent_by=user["id"], source="dashboard", channel="whatsapp",
            delivery_status=part.get("status"),
        )
    for part, file in zip(file_parts, prepared):
        message_repository.save_message(
            ticket["id"], part["sid"], "out", settings.twilio_whatsapp_from or "whatsapp",
            f"[file: {file.filename}]", sent_by=user["id"], source="dashboard", channel="whatsapp",
            delivery_status=part.get("status"),
        )
        if (row := message_repository.id_for(part["sid"])) is not None:
            attachment_service.record_outgoing(row, ticket["id"], [file])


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
    if _is_demo(ticket) or _is_whatsapp(ticket):
        # WhatsApp messages arrive by webhook; there is nothing to fetch.
        return {"demo": _is_demo(ticket), "customer": 0, "gmail": 0}
    try:
        added = thread_sync_service.sync_ticket(GmailClient(), ticket_id)
    except HttpError as error:
        raise _gmail_error(error) from error
    return {"demo": False, **added}


MAX_REPLY_FILES = 5


def reply(ticket_id: int, body: str, user: dict, close: bool = True,
          files: list[tuple[bytes, str | None, str | None]] | None = None) -> dict:
    """Send a colleague's reply (Gmail thread or WhatsApp), with optional files, then close
    (or mark answered). files: (bytes, stated content type, filename)."""
    ticket = _ticket(ticket_id)
    if ticket["status"] == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Reopen the ticket to reply")
    body = body.strip()
    files = files or []
    if not body and not files:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Write a reply or attach a file")
    if len(files) > MAX_REPLY_FILES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=f"Attach at most {MAX_REPLY_FILES} files")
    if files and _is_whatsapp(ticket) and not settings.public_base_url:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Sending files on WhatsApp needs PUBLIC_BASE_URL (the tunnel)")
    try:
        prepared = attachment_service.prepare_outgoing(ticket_id, files)
    except attachment_service.Refused as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=f"File not accepted - {error}") from error
    try:
        after = _reply(ticket, body, user, close, prepared, files)
    except Exception:
        attachment_service.discard(prepared)
        raise
    return after


def _reply(ticket: dict, body: str, user: dict, close: bool,
           prepared: list[attachment_service.Prepared], files: list) -> dict:
    ticket_id = ticket["id"]
    if _is_whatsapp(ticket):
        _send_whatsapp(ticket, body, user, prepared)
    elif _is_demo(ticket):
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
            sent = gmail.send_reply(customer_message, body,
                                    [(data, p.content_type, p.filename) for (data, _, _), p in zip(files, prepared)])
            # Our sent message must never be picked up by the poller as new work.
            gmail.add_label(sent["id"], PROCESSED_LABEL)
            _label_all(gmail, ticket_id, remove=True)
            message_id, sender = sent["id"], gmail.address
        except HttpError as error:
            raise _gmail_error(error) from error
    if not _is_whatsapp(ticket):
        message_repository.save_message(ticket_id, message_id, "out", sender, body or "(files only)",
                                        sent_by=user["id"], source="dashboard",
                                        gmail_thread_id=None if _is_demo(ticket) else thread_id)
        if prepared and (row := message_repository.id_for(message_id)) is not None:
            attachment_service.record_outgoing(row, ticket_id, prepared)
    # A colleague answered it, so it is a ticket now (if it was an enquiry).
    ticket_repository.promote(ticket_id)
    if close:
        ticket_repository.close_ticket(ticket_id, user["id"])
    else:
        ticket_repository.set_status(ticket_id, "answered")
    after = _ticket(ticket_id)
    who = ticket["customer_email"] or ticket.get("customer_phone") or "the customer"
    audit(user, "ticket.replied", f"Replied to {who} on #{ticket_id}"
          + (" on WhatsApp" if _is_whatsapp(ticket) else "") + (" and closed it" if close else ""),
          entity_type="ticket", entity_id=ticket_id, before=ticket, after=after,
          details={"reply_preview": body[:200], "sent": not _is_demo(ticket),
                   "channel": ticket.get("channel", "email"),
                   "files": [{"name": p.filename, "type": p.content_type, "size": p.size_bytes} for p in prepared]})
    if close:
        sms_service.notify_closed(after, "closed")
    return after


def close(ticket_id: int, user: dict) -> dict:
    """Close without replying. The bot answers the thread again if the customer writes back."""
    ticket = _ticket(ticket_id)
    if ticket["status"] == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The ticket is already closed")
    if not _is_demo(ticket) and not _is_whatsapp(ticket):
        try:
            _label_all(GmailClient(), ticket_id, remove=True)
        except HttpError as error:
            raise _gmail_error(error) from error
    ticket_repository.close_ticket(ticket_id, user["id"])
    after = _ticket(ticket_id)
    audit(user, "ticket.closed", f"Closed #{ticket_id} without a reply", entity_type="ticket",
          entity_id=ticket_id, before=ticket, after=after)
    sms_service.notify_closed(after, "closed")
    return after


def reopen(ticket_id: int, user: dict) -> dict:
    """Back to escalated: the needs-human label returns, so the bot leaves the thread alone."""
    ticket = _ticket(ticket_id)
    if ticket["status"] != "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only closed tickets can be reopened")
    if _is_whatsapp(ticket):
        other = ticket_repository.open_whatsapp_ticket(ticket["customer_phone"])
        if other:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"This number already has an open WhatsApp ticket, #{other['id']}. Continue there.",
            )
    elif not _is_demo(ticket):
        try:
            _label_all(GmailClient(), ticket_id, remove=False)
        except HttpError as error:
            raise _gmail_error(error) from error
    ticket_repository.set_status(ticket_id, "escalated")
    audit(user, "ticket.reopened", f"Reopened #{ticket_id}", entity_type="ticket",
          entity_id=ticket_id, before=ticket, after=_ticket(ticket_id))
    assignment_service.assign_if_needed(ticket_id)
    return _ticket(ticket_id)


def promote(ticket_id: int, user: dict) -> dict:
    """An enquiry that needs a colleague after all: make it a ticket."""
    ticket = _ticket(ticket_id)
    if not ticket_repository.promote(ticket_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This is already a ticket")
    after = _ticket(ticket_id)
    audit(user, "ticket.promoted", f"Made enquiry #{ticket_id} a ticket", entity_type="ticket",
          entity_id=ticket_id, before=ticket, after=after)
    return after


def expire_stale() -> int:
    """Auto-close answered tickets the customer has left quiet (poller). Texts them if possible."""
    days = sla_repository.auto_close_days()
    expired = ticket_repository.expire_stale(days)
    for ticket in expired:
        audit(None, "ticket.expired", f"Closed #{ticket['id']} after {days} days without a reply from the customer",
              entity_type="ticket", entity_id=ticket["id"], details={"days": days})
        sms_service.notify_closed(ticket, "expired", days)
    return len(expired)


def set_assignee(ticket_id: int, user_id: int | None, user: dict) -> dict:
    """Admins give a ticket to any active colleague (or nobody); agents can only take it."""
    ticket = _ticket(ticket_id)
    if user["role"] != "admin" and user_id != user["id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Agents can only assign tickets to themselves")
    assignee = None
    if user_id is not None:
        assignee = user_repository.get_by_id(user_id)
        if assignee is None or not assignee["active"]:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Pick an active colleague")
    if ticket.get("assigned_to") == user_id:
        return ticket
    ticket_repository.assign(ticket_id, user_id)
    if user_id is not None:
        user_repository.mark_assigned(user_id)
    after = _ticket(ticket_id)
    if assignee is None:
        summary = f"Unassigned #{ticket_id}"
    elif user_id == user["id"]:
        summary = f"Took #{ticket_id}"
    else:
        summary = f"Assigned #{ticket_id} to {assignee['full_name'] or assignee['email']}"
    audit(user, "ticket.assigned", summary, entity_type="ticket", entity_id=ticket_id, before=ticket, after=after)
    return after

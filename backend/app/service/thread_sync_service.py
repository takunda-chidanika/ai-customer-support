"""Keep a ticket's conversation in step with its Gmail threads.

Every message of a thread is saved under the ticket, including replies a colleague typed straight
into Gmail (they never reach the poller: they are not in the inbox). Saving is idempotent, so a
thread can be synced as often as needed. Reads Gmail only; it never sends or labels anything.
"""

import logging
from email.utils import parseaddr

from app.repository import message_repository, ticket_repository
from app.security.inbound_filter import is_allowed_sender
from app.service.audit import audit
from app.util.email_parsing import get_body, get_headers, sent_at

logger = logging.getLogger(__name__)


def classify(message: dict, own_address: str) -> tuple[str, str] | None:
    """(direction, source) for one thread message, or None when it must not be saved."""
    headers = get_headers(message)
    sender = parseaddr(headers.get("from", ""))[1].lower()
    if "SENT" in message.get("labelIds", []) or sender == own_address.lower():
        # Ours. The assistant and dashboard save their own replies with the right source first;
        # anything we did not save ourselves was typed in Gmail by a person.
        return "out", "gmail"
    if headers.get("auto-submitted", "no").strip().lower() != "no":
        return None
    if headers.get("precedence", "").strip().lower() in {"bulk", "list", "junk"}:
        return None
    if not is_allowed_sender(sender):
        return None
    return "in", "customer"


def sync_thread(ticket_id: int, thread: dict, own_address: str) -> dict:
    """Save the thread's messages under the ticket. Returns how many were new, by source."""
    added = {"customer": 0, "gmail": 0}
    for message in thread.get("messages", []):
        kind = classify(message, own_address)
        if kind is None:
            continue
        direction, source = kind
        headers = get_headers(message)
        sender = parseaddr(headers.get("from", ""))[1] or own_address
        new = message_repository.save_message(
            ticket_id, message["id"], direction, sender, get_body(message),
            source=source, gmail_thread_id=message.get("threadId", thread.get("id")),
            rfc_message_id=headers.get("message-id"), at=sent_at(message),
        )
        if new:
            added[source] += 1
    if added["gmail"]:
        replies = "1 reply" if added["gmail"] == 1 else f"{added['gmail']} replies"
        audit(None, "ticket.synced", f"Saved {replies} sent from Gmail on #{ticket_id}",
              entity_type="ticket", entity_id=ticket_id, details=added)
    return added


def sync_ticket(gmail, ticket_id: int) -> dict:
    """Sync every Gmail thread of a ticket."""
    total = {"customer": 0, "gmail": 0}
    for thread_id in ticket_repository.thread_ids(ticket_id):
        if thread_id.startswith("demo-"):
            continue
        added = sync_thread(ticket_id, gmail.get_thread(thread_id), gmail.address)
        for key in total:
            total[key] += added[key]
    return total


def sync_active_tickets(gmail) -> int:
    """Pick up replies colleagues sent from Gmail on open tickets (the poller calls this)."""
    count = 0
    for ticket in ticket_repository.tickets_to_sync():
        try:
            count += sum(sync_ticket(gmail, ticket["id"]).values())
        except Exception:
            logger.exception("Could not sync ticket %s", ticket["id"])
    return count

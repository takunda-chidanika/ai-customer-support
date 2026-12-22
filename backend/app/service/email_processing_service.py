import base64
import logging
from email.utils import parseaddr

from app.client.gmail_client import ESCALATED_LABEL, PROCESSED_LABEL, GmailClient
from app.repository import event_repository, message_repository, ticket_repository
from app.security.inbound_filter import is_allowed_sender, is_new_enough, skip_reason
from app.service import assignment_service, attachment_service
from app.service.audit import audit
from app.service.decision_service import decide
from app.service.thread_sync_service import sync_thread
from app.util.email_parsing import attachment_parts, format_thread, get_headers, has_attachments, referenced_ids

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


def handle_message(gmail: GmailClient, message_id: str) -> None:
    message = gmail.get_message(message_id)
    sender = parseaddr(get_headers(message).get("from", ""))[1]
    if not is_allowed_sender(sender) or not is_new_enough(message):
        # Not ours to handle: leave it untouched (no label, no event row).
        logger.debug("%s ignored (sender %s, or older than the cutoff)", message_id, sender)
        return

    event = event_repository.start_event(message_id)
    if event is None:
        gmail.add_label(message_id, PROCESSED_LABEL)
        return
    try:
        status, result = process(gmail, message)
        gmail.add_label(message_id, PROCESSED_LABEL)
        event_repository.finish_event(event["id"], status, result)
        logger.info("%s %s %s", message_id, status, result)
    except Exception as error:
        event_repository.fail_event(event["id"], str(error))
        audit(None, "email.failed", f"Could not process an email (attempt {event['attempts']}): {str(error)[:200]}",
              entity_type="event", entity_id=event["id"])
        if event["attempts"] >= MAX_ATTEMPTS:
            gmail.add_label(message_id, PROCESSED_LABEL)
        raise


def save_attachments(gmail: GmailClient, ticket_id: int, message: dict) -> None:
    """Store the files of a new customer email and describe its photos. Never raises: a file
    problem must not stop the reply."""
    try:
        parts = attachment_parts(message)
        row_id = message_repository.id_for(message["id"]) if parts else None
        if row_id is None:
            return
        files, too_big = [], []
        for part in parts[:attachment_service.MAX_FILES]:
            if part["size"] > attachment_service.max_bytes():
                too_big.append(f"larger than {attachment_service.settings.media_max_mb} MB")
                continue
            data = (base64.urlsafe_b64decode(part["data"]) if part["data"]
                    else gmail.get_attachment(message["id"], part["attachment_id"]))
            files.append((data, part["mime_type"], part["filename"]))
        saved = attachment_service.store_incoming(row_id, ticket_id, files, "gmail", refused=too_big,
                                                  total=len(parts))
        if saved:
            audit(None, "attachment.received", f"Saved {len(saved)} file{'s' if len(saved) > 1 else ''} from email on #{ticket_id}",
                  entity_type="ticket", entity_id=ticket_id, details={"types": [a["content_type"] for a in saved]})
            attachment_service.describe_pending(row_id)
    except Exception:
        logger.exception("Could not save the attachments of %s", message.get("id"))


def process(gmail: GmailClient, message: dict) -> tuple[str, dict]:
    message_id = message["id"]
    headers = get_headers(message)

    reason = skip_reason(message, headers, gmail.address)
    if reason:
        return "skipped", {"reason": reason}

    sender = parseaddr(headers.get("from", ""))[1]
    subject = headers.get("subject", "")
    thread_id = message["threadId"]
    ticket_id = ticket_repository.ticket_for_thread(thread_id)
    joined = False
    if ticket_id is None:
        # A reply Gmail filed as a new thread still belongs to the customer's ticket.
        ticket_id = ticket_repository.find_related(referenced_ids(headers), sender, subject)
        if ticket_id is not None:
            ticket_repository.add_thread(ticket_id, thread_id)
            joined = True
            audit(None, "ticket.thread_joined", f"Added a new email thread from {sender} to #{ticket_id}",
                  entity_type="ticket", entity_id=ticket_id, details={"subject": subject[:200]})
        else:
            ticket_id = ticket_repository.upsert_ticket(thread_id, sender, subject)
    else:
        ticket_repository.touch(ticket_id)

    thread = gmail.get_thread(thread_id)
    # Saves this email and any other message of the thread we don't have yet, such as a reply
    # a colleague typed in Gmail.
    sync_thread(ticket_id, thread, gmail.address)
    save_attachments(gmail, ticket_id, message)

    if gmail.is_escalated(thread):
        # A colleague owns this thread until they remove the needs-human label.
        return "skipped", {"reason": "thread is escalated", "ticket_id": ticket_id}
    if joined and (ticket_repository.get_ticket(ticket_id) or {}).get("status") == "escalated":
        # The ticket is with a colleague: keep the bot out of its new thread too.
        gmail.add_thread_label(thread_id, ESCALATED_LABEL)
        return "skipped", {"reason": "ticket is escalated", "ticket_id": ticket_id}

    decision = decide(format_thread(thread, gmail.address), has_attachments(message))

    sent = gmail.send_reply(message, decision.reply)
    message_repository.save_message(ticket_id, sent["id"], "out", gmail.address, decision.reply,
                                    source="assistant", gmail_thread_id=thread_id)
    if decision.action == "escalate":
        gmail.add_label(message_id, ESCALATED_LABEL)
        ticket_repository.update_ticket(ticket_id, "escalated", decision.section, decision.proposed_action)
        audit(None, "ticket.escalated", f"Escalated #{ticket_id} from {sender} to a colleague"
              + (f" (proposed: {decision.proposed_action})" if decision.proposed_action else ""),
              entity_type="ticket", entity_id=ticket_id,
              details={"reason": decision.reason[:300]})
        assignment_service.assign_if_needed(ticket_id)
    else:
        ticket_repository.update_ticket(ticket_id, "answered", decision.section)
        audit(None, "ticket.ai_replied", f"The assistant answered {sender} on #{ticket_id}",
              entity_type="ticket", entity_id=ticket_id, details={"reply_preview": decision.reply[:200]})
    return "processed", decision.model_dump()

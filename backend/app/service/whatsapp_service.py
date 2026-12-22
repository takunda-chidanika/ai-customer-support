"""WhatsApp conversations through Twilio: the same decision, escalation and audit as email.

The webhook saves the customer's message and answers Twilio at once; `answer` then runs the AI
in the background and replies through Twilio. One open ticket per phone number.
"""

import logging
import threading
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from app.client import twilio_client
from app.config.settings import settings
from app.repository import event_repository, message_repository, ticket_repository
from app.service import assignment_service, attachment_service, whatsapp_menu
from app.service.audit import audit
from app.service.decision_service import decide

logger = logging.getLogger(__name__)
MAX_BODY = 4000
MENU_AGAIN_AFTER = timedelta(minutes=30)  # a second "hi" within this gets an AI reply, not the menu
HANDOFF = "Thanks - a colleague will reply to you here during business hours."
HOLDING_NOTE = "Thanks - your message is with a colleague, who will reply here soon."
STILL_WITH_COLLEAGUE = "A colleague is still looking at your earlier request and will reply here."
HOLDING_NOTE_EVERY = timedelta(hours=2)
_ticket_locks: defaultdict[int, threading.Lock] = defaultdict(threading.Lock)


def phone_from(address: str) -> str:
    """'whatsapp:+263 77 123 4567' -> '+263771234567'."""
    digits = "".join(ch for ch in address.removeprefix("whatsapp:") if ch.isdigit())
    return f"+{digits}" if digits else ""


def is_allowed(phone: str) -> bool:
    return bool(phone) and phone in settings.allowed_phones


def receive(provider_id: str, phone: str, body: str, media_count: int,
            choice: str | None = None, media: list[tuple[str, str]] | None = None) -> dict | None:
    """Save an incoming WhatsApp message. Returns the job for `answer`, or None for a repeat.

    `choice` is the id of a tapped menu item. A bare number (or an item's title) sent right after
    the menu counts as a pick too. A pick is saved as the full question, so the ticket page and
    the AI read it naturally.
    """
    event = event_repository.start_event(provider_id)
    if event is None:
        return None  # Twilio retried a message we already have
    body = body.strip()[:MAX_BODY]
    subject = " ".join(body.split())[:60] or "WhatsApp message"
    ticket, created = ticket_repository.open_or_create_whatsapp_ticket(phone, subject)

    item = _picked(ticket["id"], body, choice) if not media_count else None
    if item:
        body = f"{item.title}: {item.question}" if item.question else item.title
        if created:
            ticket_repository.set_subject(ticket["id"], item.title)
    text = body + (f"\n[{media_count} attachment{'s' if media_count > 1 else ''}]" if media_count else "")
    message_repository.save_message(
        ticket["id"], provider_id, "in", phone, text or "(empty message)",
        source="customer", channel="whatsapp", at=datetime.now(UTC),
    )
    return {"event": event, "ticket_id": ticket["id"], "provider_id": provider_id,
            "media_count": media_count, "new_ticket": created, "choice": item.id if item else None,
            "media": media or []}


def _picked(ticket_id: int, body: str, choice: str | None) -> whatsapp_menu.Item | None:
    menu = whatsapp_menu.load()
    if choice and (item := menu.by_id(choice)):
        return item
    messages = message_repository.list_messages(ticket_id)
    if messages and messages[-1]["direction"] == "out" and _is_menu(messages[-1]):
        return menu.by_number(body) or menu.by_title(body)
    return None


def _is_menu(message: dict) -> bool:
    return message["direction"] == "out" and message["body"].startswith(whatsapp_menu.load().welcome)


def _menu_sent_recently(messages: list[dict]) -> bool:
    since = datetime.now(UTC) - MENU_AGAIN_AFTER
    return any(_is_menu(m) and m["created_at"] >= since for m in messages)


def transcript(ticket_id: int) -> str:
    """The conversation as plain text for the AI, oldest first (like format_thread for email)."""
    lines = ["Channel: WhatsApp chat (keep replies short and plain)"]
    for m in message_repository.list_messages(ticket_id):
        who = "Customer" if m["direction"] == "in" else f"{settings.company_name} support"
        lines.append(f"{who}:\n{m['body']}")
    return "\n\n".join(lines)


def answer(job: dict) -> None:
    """Background: decide, reply on WhatsApp, update the ticket. Never raises."""
    event, ticket_id = job["event"], job["ticket_id"]
    try:
        if job.get("media"):
            _save_media(ticket_id, job["provider_id"], job["media"])
        with _ticket_locks[ticket_id]:
            status, result = _answer(ticket_id, job["provider_id"], job["media_count"], job.get("choice"))
        event_repository.finish_event(event["id"], status, result)
        logger.info("WhatsApp %s %s", job["provider_id"], status)
    except Exception as error:
        logger.exception("WhatsApp message %s failed", job["provider_id"])
        event_repository.fail_event(event["id"], str(error))
        audit(None, "whatsapp.failed", f"Could not answer a WhatsApp message on #{ticket_id}: {str(error)[:200]}",
              entity_type="ticket", entity_id=ticket_id)


def _save_media(ticket_id: int, provider_id: str, media: list[tuple[str, str]]) -> None:
    """Download what the customer sent, store it, and write staff notes for photos.
    A failure is noted on the message; the reply still goes out."""
    message_id = message_repository.id_for(provider_id)
    if message_id is None:
        return
    files, failed = [], 0
    for url, declared in media[:attachment_service.MAX_FILES]:
        try:
            data, served_type = twilio_client.download_media(url, attachment_service.max_bytes())
            files.append((data, declared or served_type, None))
        except twilio_client.TwilioError as error:
            logger.warning("Could not download WhatsApp media on #%s: %s", ticket_id, error)
            failed += 1
    if failed:
        message_repository.append_note(message_id, f"[{failed} file{'s' if failed > 1 else ''} could not be downloaded]")
    saved = attachment_service.store_incoming(message_id, ticket_id, files, "whatsapp", total=len(media))
    if saved:
        audit(None, "attachment.received", f"Saved {len(saved)} file{'s' if len(saved) > 1 else ''} from WhatsApp on #{ticket_id}",
              entity_type="ticket", entity_id=ticket_id,
              details={"types": [a["content_type"] for a in saved]})
        attachment_service.describe_pending(message_id)


def _answer(ticket_id: int, provider_id: str, media_count: int, choice: str | None = None) -> tuple[str, dict]:
    ticket = ticket_repository.get_ticket(ticket_id)
    messages = message_repository.list_messages(ticket_id)
    if messages and messages[-1]["direction"] == "out":
        # Two quick messages: the first run already answered both.
        return "skipped", {"reason": "answered together with an earlier message", "ticket_id": ticket_id}

    who = ticket["customer_phone"]
    if ticket["status"] == "escalated":
        return _while_escalated(ticket_id, who, messages, media_count)
    if choice == whatsapp_menu.HUMAN:
        _send_and_save(ticket_id, who, HANDOFF)
        ticket_repository.update_ticket(ticket_id, "escalated", None, None)
        audit(None, "ticket.escalated", f"Escalated WhatsApp #{ticket_id} from {who}: asked for a person from the menu",
              entity_type="ticket", entity_id=ticket_id, details={"reason": "customer asked for a person from the menu"})
        assignment_service.assign_if_needed(ticket_id)
        return "processed", {"action": "escalate", "reason": "asked for a person", "ticket_id": ticket_id,
                             "channel": "whatsapp", "menu_choice": choice}

    if not choice and not media_count and whatsapp_menu.is_greeting(messages[-1]["body"]) \
            and not _menu_sent_recently(messages):
        _send_menu(ticket_id, who)
        # Answered: nothing for a colleague to do; auto-close tidies it up if they never pick.
        ticket_repository.update_ticket(ticket_id, "answered")
        audit(None, "whatsapp.menu_sent", f"Sent the welcome menu to {who} on WhatsApp #{ticket_id}",
              entity_type="ticket", entity_id=ticket_id)
        return "processed", {"action": "menu", "ticket_id": ticket_id, "channel": "whatsapp"}

    decision = decide(transcript(ticket_id), has_attachments=media_count > 0)
    _send_and_save(ticket_id, who, decision.reply)
    if decision.action == "escalate":
        ticket_repository.update_ticket(ticket_id, "escalated", decision.section, decision.proposed_action)
        assignment_service.assign_if_needed(ticket_id)
        audit(None, "ticket.escalated", f"Escalated WhatsApp #{ticket_id} from {who} to a colleague"
              + (f" (proposed: {decision.proposed_action})" if decision.proposed_action else ""),
              entity_type="ticket", entity_id=ticket_id, details={"reason": decision.reason[:300]})
    else:
        ticket_repository.update_ticket(ticket_id, "answered", decision.section)
        audit(None, "ticket.ai_replied", f"The assistant answered {who} on WhatsApp #{ticket_id}",
              entity_type="ticket", entity_id=ticket_id, details={"reply_preview": decision.reply[:200]})
    return "processed", {**decision.model_dump(), "ticket_id": ticket_id, "channel": "whatsapp",
                         **({"menu_choice": choice} if choice else {})}


def _while_escalated(ticket_id: int, who: str, messages: list[dict], media_count: int) -> tuple[str, dict]:
    """A colleague owns the ticket. General questions the knowledge base answers still get an
    answer; anything else gets a short holding note, at most once every 2 hours."""
    decision = decide(transcript(ticket_id), has_attachments=media_count > 0)
    if decision.action == "reply":
        _send_and_save(ticket_id, who, f"{decision.reply}\n\n{STILL_WITH_COLLEAGUE}")
        audit(None, "ticket.ai_replied", f"The assistant answered {who} on WhatsApp #{ticket_id} while a colleague has it",
              entity_type="ticket", entity_id=ticket_id,
              details={"reply_preview": decision.reply[:200], "while_escalated": True})
        return "processed", {**decision.model_dump(), "ticket_id": ticket_id, "channel": "whatsapp",
                             "while_escalated": True}
    since = datetime.now(UTC) - HOLDING_NOTE_EVERY
    if any(m["direction"] == "out" and m["body"] == HOLDING_NOTE and m["created_at"] >= since for m in messages):
        return "skipped", {"reason": "ticket is escalated; holding note already sent", "ticket_id": ticket_id}
    _send_and_save(ticket_id, who, HOLDING_NOTE)
    audit(None, "whatsapp.holding_note", f"Told {who} a colleague has WhatsApp #{ticket_id}",
          entity_type="ticket", entity_id=ticket_id, details={"reason": decision.reason[:300]})
    return "processed", {"action": "holding_note", "ticket_id": ticket_id, "channel": "whatsapp"}


def _send_and_save(ticket_id: int, phone: str, text: str) -> None:
    for part in twilio_client.send_whatsapp(phone, text):
        _save_out(ticket_id, part, part.get("body") or text)


def _send_menu(ticket_id: int, phone: str) -> None:
    """The welcome list (tap to pick) or, without a ContentSid, the numbered text version."""
    menu = whatsapp_menu.load()
    if settings.twilio_menu_content_sid:
        part = twilio_client.send_whatsapp_content(phone, settings.twilio_menu_content_sid)
        _save_out(ticket_id, part, menu.text())
    else:
        _send_and_save(ticket_id, phone, menu.text())


def _save_out(ticket_id: int, part: dict, body: str) -> None:
    message_repository.save_message(
        ticket_id, part["sid"], "out", settings.twilio_whatsapp_from or "whatsapp", body,
        source="assistant", channel="whatsapp", delivery_status=part.get("status"),
    )

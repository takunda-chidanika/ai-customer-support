"""One-way SMS to customers when their ticket closes or expires.

Text comes from fixed templates, never from the AI. Replies to these SMS are not read, and the
text says so. A failed SMS never undoes or blocks the close.
"""

import logging

from app.client import twilio_client
from app.config.settings import settings
from app.repository import sms_repository
from app.service.audit import audit

logger = logging.getLogger(__name__)
NO_REPLY = "This is an automatic SMS, replies are not read."


def message(ticket: dict, kind: str, days: int | None = None) -> str:
    ref = f"#{ticket['id']}"
    company = settings.company_name
    if kind == "expired":
        quiet = f"{days} days" if days else "a while"
        text = (f"{company}: your support ticket {ref} was closed after {quiet} without a reply. "
                f"Need more help? Message us on WhatsApp or email and quote {ref}.")
    else:
        text = (f"{company}: your support ticket {ref} is now closed. "
                f"Need more help? Message us on WhatsApp or email and quote {ref}.")
    return f"{text} {NO_REPLY}"


def notify_closed(ticket: dict, kind: str = "closed", days: int | None = None) -> str:
    """Text the customer about a close. Returns what happened: sent, skipped, duplicate, failed."""
    phone = ticket.get("customer_phone")
    if not phone or not settings.sms_ready or not ticket.get("closed_at"):
        return "skipped"
    if settings.allowed_phones and phone not in settings.allowed_phones:
        return "skipped"  # testing: only the allowed numbers get texts
    body = message(ticket, kind, days)
    sms_id = sms_repository.claim(ticket["id"], kind, ticket["closed_at"], phone, body)
    if sms_id is None:
        return "duplicate"
    try:
        sent = twilio_client.send_sms(phone, body)
    except Exception as error:  # Twilio or network: record it, keep the close
        logger.warning("SMS for ticket %s failed: %s", ticket["id"], error)
        sms_repository.mark_failed(sms_id, str(error))
        audit(None, "sms.failed", f"Could not text the customer about #{ticket['id']}: {str(error)[:150]}",
              entity_type="ticket", entity_id=ticket["id"], details={"kind": kind})
        return "failed"
    sms_repository.mark_sent(sms_id, sent.get("sid", ""), sent.get("status", "queued"))
    audit(None, "sms.sent", f"Texted the customer that #{ticket['id']} is {'expired' if kind == 'expired' else 'closed'}",
          entity_type="ticket", entity_id=ticket["id"], details={"kind": kind})
    return "sent"

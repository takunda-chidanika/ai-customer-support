"""Record who did what. Never breaks the action being recorded: a failed write is only logged.

Only allow-listed fields are ever stored as changes, so passwords and tokens can't leak in.
"""

import logging
from contextvars import ContextVar

from app.repository import audit_repository

logger = logging.getLogger(__name__)

# Set per request by middleware in app.main, so services need not pass the request around.
client_ip: ContextVar[str | None] = ContextVar("client_ip", default=None)

SAFE_FIELDS = {
    "user": {"email", "full_name", "role", "active"},
    "kb_entry": {"section", "title", "content"},
    "ticket": {"status", "subject", "customer_email", "customer_phone", "channel", "proposed_action",
               "category", "closed_reason", "assigned_to", "assigned_to_name", "kind"},
    "sla": {"auto_close_days", "at_risk_percent", "business_hours", "targets", "holiday",
            "auto_assign", "remind_after_minutes", "reassign_after_minutes"},
}


def actor_label(user: dict | None) -> str:
    if not user:
        return "system"
    return f"{user.get('full_name') or user.get('email')} <{user.get('email')}>"


def diff(entity_type: str, before: dict | None, after: dict | None) -> dict | None:
    """{field: {before, after}} for allow-listed fields that differ."""
    allowed = SAFE_FIELDS.get(entity_type, set())
    before, after = before or {}, after or {}
    changes = {}
    for key in sorted(allowed):
        old, new = before.get(key), after.get(key)
        if old != new and (key in before or key in after):
            changes[key] = {"before": old, "after": new}
    return changes or None


def audit(user: dict | None, action: str, summary: str, *, entity_type: str | None = None,
          entity_id: object = None, before: dict | None = None, after: dict | None = None,
          details: dict | None = None) -> None:
    """details: extra non-secret facts (e.g. a reply preview); merged with the field changes."""
    try:
        changes = diff(entity_type, before, after) if (before or after) and entity_type else None
        if details:
            changes = {**(changes or {}), **details}
        audit_repository.record(
            user["id"] if user else None, actor_label(user), action, entity_type,
            None if entity_id is None else str(entity_id), summary, changes, client_ip.get(),
        )
    except Exception:
        logger.exception("Could not write the audit log for %s", action)

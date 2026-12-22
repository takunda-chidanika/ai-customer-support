"""The bell: stored-data notifications plus SLA alerts worked out now."""

from datetime import UTC, datetime, timedelta

from app.repository import notification_repository
from app.service import sla_service

LIMIT = 20


def _minutes(value: float) -> str:
    value = abs(value)
    hours, minutes = divmod(round(value), 60)
    return f"{hours}h {minutes}m" if hours else f"{minutes}m"


def list_for_user(user_id: int) -> dict:
    base = notification_repository.list_for_user(user_id, LIMIT)
    seen = base.pop("seen_at")
    since = datetime.now(UTC) - timedelta(days=notification_repository.WINDOW_DAYS)
    alerts = []
    for alert in sla_service.running_alerts():
        if alert["at"] is None or alert["at"] < since:
            continue
        ticket = alert["ticket"]
        label = sla_service.CLOCK_LABELS[alert["clock"]].lower()
        subject = ticket["subject"] or "(no subject)"
        if alert["state"] == "overdue":
            title, kind = f"SLA breached: #{ticket['id']} {subject}", "sla-breached"
            detail = f"{label.capitalize()} target passed - {ticket['customer_email'] or ticket.get('customer_phone') or ''}"
        else:
            title, kind = f"SLA at risk: #{ticket['id']} {subject}", "sla-at-risk"
            detail = f"{label.capitalize()} target nearly used - {ticket['customer_email'] or ticket.get('customer_phone') or ''}"
        alerts.append({"kind": kind, "title": title, "detail": detail, "link": f"/tickets/{ticket['id']}",
                       "at": alert["at"], "unread": seen is None or alert["at"] > seen})
    items = sorted(base["items"] + alerts, key=lambda item: item["at"], reverse=True)[:LIMIT]
    return {"unread_count": base["unread_count"] + sum(a["unread"] for a in alerts), "items": items}

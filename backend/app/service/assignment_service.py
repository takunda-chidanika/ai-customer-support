"""Auto-assignment of escalated tickets, reminders for away colleagues, and reassignment.

Who gets a ticket: an active agent (admins only when there are no active agents), chosen by
  1. online first (seen on the dashboard in the last 15 minutes),
  2. then the fewest escalated tickets they already hold,
  3. then whoever has waited longest since their last assignment.
If the assignee is still away `remind_after_minutes` after the assignment and no colleague has
answered, they get one reminder (by email when ASSIGNMENT_EMAILS is on). If they are still away
`reassign_after_minutes` after that, the ticket moves to the next agent and the clock restarts.
"""

import logging
from datetime import UTC, datetime, timedelta

from app.config.settings import settings
from app.repository import sla_repository, ticket_repository, user_repository
from app.service.audit import audit

logger = logging.getLogger(__name__)
ONLINE_WINDOW = timedelta(minutes=15)
NEVER = datetime.min.replace(tzinfo=UTC)


def is_online(user: dict, now: datetime | None = None) -> bool:
    seen = user.get("last_seen_at")
    return seen is not None and seen >= (now or datetime.now(UTC)) - ONLINE_WINDOW


def rank(candidates: list[dict], now: datetime | None = None) -> list[dict]:
    """Best candidate first: online, least busy, longest since their last assignment."""
    now = now or datetime.now(UTC)
    return sorted(candidates, key=lambda u: (not is_online(u, now), u["open_count"],
                                             u.get("last_assigned_at") or NEVER, u["id"]))


def pick_agent(exclude: int | None = None, now: datetime | None = None) -> dict | None:
    for role in ("agent", "admin"):
        candidates = user_repository.assignment_candidates(role)
        if candidates:
            ranked = [u for u in rank(candidates, now) if u["id"] != exclude]
            return ranked[0] if ranked else None
    return None


def assign_if_needed(ticket_id: int) -> dict | None:
    """Give a newly escalated ticket to the best agent, unless it already has an active one.
    Never raises: the poller's sweep catches anything missed here."""
    try:
        if not sla_repository.assignment_settings()["auto_assign"]:
            return None
        agent = pick_agent()
        if agent is None:
            return None
        row = ticket_repository.assign(ticket_id, agent["id"], only_from=None)
        if row is None:
            return None  # already has an active assignee
        user_repository.mark_assigned(agent["id"])
        audit(None, "ticket.assigned", f"Auto-assigned #{ticket_id} to {_name(agent)} (least busy"
              f"{', online' if is_online(agent) else ''})", entity_type="ticket", entity_id=ticket_id,
              details={"assigned_to": agent["id"], "open_tickets": agent["open_count"]})
        return agent
    except Exception:
        logger.exception("Could not auto-assign ticket %s", ticket_id)
        return None


def run_due(now: datetime | None = None) -> dict:
    """Poller job: assign what's unassigned, remind away assignees, move tickets on."""
    now = now or datetime.now(UTC)
    rules = sla_repository.assignment_settings()
    done = {"assigned": 0, "reminded": 0, "reassigned": 0}
    if rules["auto_assign"]:
        for row in ticket_repository.escalated_without_assignee():
            done["assigned"] += assign_if_needed(row["id"]) is not None
    remind_after = timedelta(minutes=rules["remind_after_minutes"])
    reassign_after = timedelta(minutes=rules["reassign_after_minutes"])
    for ticket in ticket_repository.waiting_assignments():
        if is_online(ticket, now):
            continue  # they're on the dashboard; the bell shows it
        if ticket["reminded_at"] is None:
            if now - ticket["assigned_at"] >= remind_after:
                remind(ticket, now)
                done["reminded"] += 1
        elif rules["auto_assign"] and rules["reassign_after_minutes"] and now - ticket["reminded_at"] >= reassign_after:
            done["reassigned"] += reassign(ticket, now)
    return done


def remind(ticket: dict, now: datetime) -> None:
    waited = _minutes(now - ticket["assigned_at"])
    emailed = False
    if settings.assignment_emails and ticket["assignee_email"]:
        try:
            send_email(ticket["assignee_email"], f"Ticket #{ticket['id']} is waiting for you", _reminder_body(ticket, waited))
            emailed = True
        except Exception:
            logger.exception("Could not email the reminder for ticket %s", ticket["id"])
    ticket_repository.mark_reminded(ticket["id"])
    audit(None, "assignment.reminder_sent",
          f"Reminded {ticket['assignee_name'] or ticket['assignee_email']} about #{ticket['id']} after {waited}"
          + ("" if emailed else " (email off)"),
          entity_type="ticket", entity_id=ticket["id"], details={"emailed": emailed, "assigned_to": ticket["assigned_to"]})


def reassign(ticket: dict, now: datetime) -> bool:
    agent = pick_agent(exclude=ticket["assigned_to"], now=now)
    if agent is None:
        return False  # nobody else: it stays with the current assignee
    if ticket_repository.assign(ticket["id"], agent["id"], only_from=ticket["assigned_to"]) is None:
        return False  # someone changed it meanwhile
    user_repository.mark_assigned(agent["id"])
    audit(None, "ticket.reassigned",
          f"Moved #{ticket['id']} from {ticket['assignee_name'] or 'the previous agent'} to {_name(agent)}: "
          "no reply and away from the dashboard",
          entity_type="ticket", entity_id=ticket["id"],
          details={"from": ticket["assigned_to"], "assigned_to": agent["id"]})
    return True


def send_email(to: str, subject: str, body: str) -> None:
    from app.client.gmail_client import GmailClient  # Gmail only when an email really goes out

    GmailClient().send_email(to, subject, body)


def _reminder_body(ticket: dict, waited: str) -> str:
    first = (ticket["assignee_name"] or "").split(" ")[0] or "Hi"
    return (
        f"{first},\n\n"
        f"Ticket #{ticket['id']} was assigned to you {waited} ago and is still waiting for a reply.\n\n"
        f"Subject: {ticket['subject'] or '(no subject)'}\n"
        f"Customer: {ticket['customer']} ({ticket['channel']})\n\n"
        f"Open it: {settings.dashboard_url.rstrip('/')}/tickets/{ticket['id']}\n\n"
        "If nobody answers it soon, it moves to another colleague.\n\n"
        f"{settings.company_name} support dashboard"
    )


def _minutes(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def _name(user: dict) -> str:
    return user.get("full_name") or user.get("email") or f"user {user['id']}"

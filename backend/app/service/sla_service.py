"""Service levels, measured in business hours (Harare time).

Three clocks per ticket:
- first_response: first customer email -> first reply (from the assistant or a colleague).
- pickup: escalated -> a colleague replies or closes the ticket.
- close: first customer email -> closed, for tickets that needed a person.

SLA state is worked out when it is read, from the ticket's timestamps, so it is always current
and needs no background job.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.config.settings import settings
from app.repository import sla_repository
from app.repository.database import connect

CLOCKS = ("first_response", "pickup", "close")
CLOCK_LABELS = {"first_response": "First response", "pickup": "Escalation pickup", "close": "Time to close"}
_MAX_DAYS = 3660  # stop searching for open hours after ten years (e.g. every day closed)


@dataclass
class Calendar:
    """Working hours per ISO weekday (1 = Monday) and public holidays, in one time zone."""

    hours: dict[int, tuple[time, time]]
    holidays: set[date] = field(default_factory=set)
    tz: ZoneInfo = field(default_factory=lambda: ZoneInfo(settings.timezone))

    def window(self, day: date) -> tuple[datetime, datetime] | None:
        """The open period of a day (aware datetimes), or None when closed."""
        if day in self.holidays or day.isoweekday() not in self.hours:
            return None
        opens, closes = self.hours[day.isoweekday()]
        return (datetime.combine(day, opens, self.tz), datetime.combine(day, closes, self.tz))


def business_minutes(start: datetime, end: datetime, calendar: Calendar) -> float:
    """Working minutes between two instants (0 if end is not after start)."""
    if end <= start:
        return 0.0
    day = start.astimezone(calendar.tz).date()
    last = end.astimezone(calendar.tz).date()
    total = 0.0
    while day <= last:
        window = calendar.window(day)
        if window:
            lo, hi = max(start, window[0]), min(end, window[1])
            if hi > lo:
                total += (hi - lo).total_seconds() / 60
        day += timedelta(days=1)
    return total


def due_at(start: datetime, minutes: float, calendar: Calendar) -> datetime | None:
    """The instant `minutes` working minutes after start (None if the calendar has no hours)."""
    remaining = minutes
    day = start.astimezone(calendar.tz).date()
    for _ in range(_MAX_DAYS):
        window = calendar.window(day)
        if window:
            lo = max(start, window[0])
            available = (window[1] - lo).total_seconds() / 60
            if available > 0:
                if remaining <= available:
                    return (lo + timedelta(minutes=remaining)).astimezone(UTC)
                remaining -= available
        day += timedelta(days=1)
    return None


# ---------- rules ----------


@dataclass
class Rules:
    calendar: Calendar
    at_risk_percent: int
    targets: dict[tuple[str, str | None], int]

    def target(self, clock: str, section: str | None) -> int | None:
        return self.targets.get((clock, section)) or self.targets.get((clock, None))


def load_rules() -> Rules:
    rules = sla_repository.get_rules()
    calendar = Calendar(
        hours={row["weekday"]: (row["opens"], row["closes"]) for row in rules["business_hours"]},
        holidays={row["day"] for row in rules["holidays"]},
    )
    targets = {(row["clock"], row["section"]): row["minutes"] for row in rules["targets"]}
    return Rules(calendar, rules["at_risk_percent"], targets)


# ---------- per ticket ----------


def _clock_state(start, stop, target, rules: Rules, now: datetime) -> dict | None:
    if start is None or target is None:
        return None
    due = due_at(start, target, rules.calendar)
    if stop is not None:
        used = business_minutes(start, stop, rules.calendar)
        state = "met" if used <= target else "breached"
        return {"state": state, "started_at": start, "stopped_at": stop, "due_at": due,
                "target_minutes": target, "used_minutes": round(used, 1),
                "remaining_minutes": round(target - used, 1)}
    used = business_minutes(start, now, rules.calendar)
    if used > target:
        state = "overdue"
    elif used >= target * rules.at_risk_percent / 100:
        state = "at_risk"
    else:
        state = "on_track"
    at_risk_at = due_at(start, target * rules.at_risk_percent / 100, rules.calendar)
    return {"state": state, "started_at": start, "stopped_at": None, "due_at": due,
            "at_risk_at": at_risk_at, "target_minutes": target, "used_minutes": round(used, 1),
            "remaining_minutes": round(target - used, 1)}


def _timeline(ticket_ids: list[int]) -> dict[int, dict]:
    """First inbound, first outbound, and colleague replies per ticket, in one query."""
    if not ticket_ids:
        return {}
    with connect() as conn:
        rows = conn.execute(
            """
            select ticket_id,
                   min(created_at) filter (where direction = 'in') as first_in,
                   min(created_at) filter (where direction = 'out') as first_out,
                   array_agg(created_at order by created_at)
                     filter (where source in ('dashboard', 'gmail')) as human_replies
            from messages where ticket_id = any(%s)
            group by ticket_id
            """,
            (ticket_ids,),
        ).fetchall()
    return {row["ticket_id"]: row for row in rows}


def clocks_for(tickets: list[dict], rules: Rules | None = None, now: datetime | None = None) -> dict[int, dict]:
    """{ticket id: {first_response, pickup, close}} - each a state dict or None (not applicable)."""
    rules = rules or load_rules()
    now = now or datetime.now(UTC)
    timeline = _timeline([t["id"] for t in tickets])
    result: dict[int, dict] = {}
    for ticket in tickets:
        times = timeline.get(ticket["id"], {})
        first_in = times.get("first_in") or ticket["created_at"]
        first_out = times.get("first_out")
        if first_out is not None and first_out < first_in:
            first_out = None
        section = ticket.get("category")
        escalated_at = ticket.get("escalated_at")
        needs_person = escalated_at is not None and ticket["status"] in ("escalated", "closed")

        pickup_stop = None
        if needs_person:
            later = [t for t in (times.get("human_replies") or []) if t >= escalated_at]
            stops = [s for s in (later[0] if later else None, ticket.get("closed_at")) if s is not None]
            pickup_stop = min(stops) if stops else None
            if ticket["status"] == "closed" and pickup_stop is None:
                pickup_stop = ticket.get("closed_at")

        result[ticket["id"]] = {
            "first_response": _clock_state(
                first_in, first_out, rules.target("first_response", section), rules, now),
            "pickup": _clock_state(
                escalated_at, pickup_stop, rules.target("pickup", section), rules, now)
            if needs_person else None,
            "close": _clock_state(
                first_in, ticket.get("closed_at") if ticket["status"] == "closed" else None,
                rules.target("close", section), rules, now)
            if needs_person else None,
        }
    return result


SEVERITY = {"overdue": 4, "at_risk": 3, "on_track": 2, "breached": 1, "met": 0}


def headline(clocks: dict) -> dict | None:
    """The clock to show in a list: a running one first (most urgent), else the worst finished."""
    present = [(name, c) for name, c in clocks.items() if c]
    running = [(n, c) for n, c in present if c["stopped_at"] is None]
    pool = running or present
    if not pool:
        return None
    name, clock = max(pool, key=lambda item: (SEVERITY[item[1]["state"]], -item[1]["remaining_minutes"]))
    return {"clock": name, "label": CLOCK_LABELS[name], **clock}


def with_sla(tickets: list[dict]) -> list[dict]:
    clocks = clocks_for(tickets)
    return [{**t, "sla": headline(clocks[t["id"]])} for t in tickets]


def detail(ticket: dict) -> dict:
    clocks = clocks_for([ticket])[ticket["id"]]
    return {**ticket, "sla": headline(clocks),
            "sla_clocks": [{"clock": n, "label": CLOCK_LABELS[n], **c} for n, c in clocks.items() if c]}


def running_alerts(now: datetime | None = None) -> list[dict]:
    """At-risk and overdue running clocks on open escalations, for the bell.

    Each alert is timestamped when the line was crossed, so 'unread' works like other items."""
    now = now or datetime.now(UTC)
    with connect() as conn:
        tickets = conn.execute("select * from tickets where status = 'escalated'").fetchall()
    clocks = clocks_for(tickets, now=now)
    alerts = []
    for ticket in tickets:
        for name, clock in clocks[ticket["id"]].items():
            if not clock or clock["stopped_at"] is not None or name == "first_response":
                continue
            if clock["state"] == "overdue":
                alerts.append({"ticket": ticket, "clock": name, "state": "overdue", "at": clock["due_at"]})
            elif clock["state"] == "at_risk":
                alerts.append({"ticket": ticket, "clock": name, "state": "at_risk", "at": clock["at_risk_at"]})
    return alerts


def compliance(tickets: list[dict], rules: Rules | None = None) -> dict:
    """Finished clocks per clock: met, breached, and % met (None when nothing finished)."""
    clocks = clocks_for(tickets, rules)
    counts: dict[str, dict] = defaultdict(lambda: {"met": 0, "breached": 0})
    for per_ticket in clocks.values():
        for name, clock in per_ticket.items():
            if clock and clock["state"] in ("met", "breached"):
                counts[name][clock["state"]] += 1
    out = {}
    for name in CLOCKS:
        met, breached = counts[name]["met"], counts[name]["breached"]
        out[name] = {"met": met, "breached": breached,
                     "percent": round(100 * met / (met + breached), 1) if met + breached else None}
    return out

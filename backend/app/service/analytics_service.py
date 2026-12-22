"""The dashboard figures: SQL aggregates from analytics_repository, plus trends and SLA from
sla_service (business-hours maths happens in Python)."""

from datetime import UTC, date, datetime, timedelta
from statistics import median
from zoneinfo import ZoneInfo

from app.config.settings import settings
from app.repository import analytics_repository
from app.service import sla_service


def _bucket_start(day: date, weekly: bool) -> date:
    return day - timedelta(days=day.weekday()) if weekly else day


def _median(values: list[float]) -> float | None:
    return round(median(values), 1) if values else None


def summary(days: int) -> dict:
    data = analytics_repository.summary(days)
    tz = ZoneInfo(settings.timezone)
    now = datetime.now(UTC)
    rules = sla_service.load_rules()
    weekly = days > 31

    tickets = analytics_repository.window_tickets(days)
    clocks = sla_service.clocks_for(tickets, rules, now)
    human = analytics_repository.human_reply_ticket_ids([t["id"] for t in tickets]) if tickets else set()

    # Every bucket in the window, so quiet days show as zero rather than vanish from the line.
    today = now.astimezone(tz).date()
    first = _bucket_start(today - timedelta(days=days - 1), weekly)
    step = timedelta(days=7 if weekly else 1)
    buckets: dict[date, dict] = {}
    day = first
    while day <= today:
        buckets[day] = {"tickets": 0, "answered_by_ai": 0, "needed_person": 0, "first": [],
                        "pickup": [], "close": [], "met": {c: 0 for c in sla_service.CLOCKS},
                        "finished": {c: 0 for c in sla_service.CLOCKS}}
        day += step

    for ticket in tickets:
        key = _bucket_start(ticket["created_at"].astimezone(tz).date(), weekly)
        if key not in buckets:
            continue
        b = buckets[key]
        b["tickets"] += 1
        expired = ticket.get("closed_reason") == "expired"
        escalated = ticket.get("escalated_at") is not None
        if (ticket["status"] == "answered" or (expired and not escalated)) and ticket["id"] not in human:
            b["answered_by_ai"] += 1
        if ticket["status"] == "escalated" or (ticket["status"] == "closed" and (not expired or escalated)):
            b["needed_person"] += 1
        for name, clock in clocks[ticket["id"]].items():
            if not clock or clock["stopped_at"] is None:
                continue
            b["finished"][name] += 1
            b["met"][name] += clock["state"] == "met"
            if name == "first_response":
                b["first"].append(clock["used_minutes"])
            else:
                b[name].append(clock["used_minutes"] / 60)

    trend = []
    for key, b in buckets.items():
        trend.append({
            "bucket": key,
            "tickets": b["tickets"],
            "answered_by_ai": b["answered_by_ai"],
            "needed_person": b["needed_person"],
            "ai_share": round(100 * b["answered_by_ai"] / b["tickets"], 1) if b["tickets"] else None,
            "median_first_response_minutes": _median(b["first"]),
            "median_pickup_hours": _median(b["pickup"]),
            "median_close_hours": _median(b["close"]),
            **{f"sla_{c}": round(100 * b["met"][c] / b["finished"][c], 1) if b["finished"][c] else None
               for c in sla_service.CLOCKS},
            # Raw counts, so the dashboard can show a rolling rate instead of jumpy daily ones.
            "sla_counts": {c: {"met": b["met"][c], "finished": b["finished"][c]} for c in sla_service.CLOCKS},
        })

    # Open escalations, most urgent first: overdue by the most, then closest to due.
    escalated = analytics_repository.escalated_tickets()
    open_clocks = sla_service.clocks_for(escalated, rules, now)
    attention = []
    for ticket in escalated:
        head = sla_service.headline(open_clocks[ticket["id"]])
        attention.append({
            "id": ticket["id"], "subject": ticket["subject"], "customer_email": ticket["customer_email"] or ticket.get("customer_phone") or "",
            "category": ticket["category"], "proposed_action": ticket["proposed_action"],
            "escalated_at": ticket["escalated_at"], "sla": head,
        })
    attention.sort(key=lambda row: row["sla"]["remaining_minutes"] if row["sla"] else float("inf"))
    overdue_now = sum(1 for row in attention if row["sla"] and row["sla"]["state"] == "overdue")
    at_risk_now = sum(1 for row in attention if row["sla"] and row["sla"]["state"] == "at_risk")

    compliance = sla_service.compliance(tickets, rules)
    met = sum(c["met"] for c in compliance.values())
    finished = met + sum(c["breached"] for c in compliance.values())

    data.pop("daily")
    data["needs_attention"] = attention[:10]
    data["trend"] = {"bucket": "week" if weekly else "day", "points": trend}
    data["sla"] = {
        "met_percent": round(100 * met / finished, 1) if finished else None,
        "breached": finished - met,
        "overdue_now": overdue_now,
        "at_risk_now": at_risk_now,
        "by_clock": compliance,
        "median_pickup_hours": _median([c["pickup"]["used_minutes"] / 60 for c in clocks.values()
                                        if c["pickup"] and c["pickup"]["stopped_at"]]),
    }
    return data

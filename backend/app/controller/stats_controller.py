"""Stat cards for the table pages: at most four per page."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.repository import stats_repository, ticket_repository
from app.security.auth import get_current_user, require_role
from app.service import sla_service

router = APIRouter(prefix="/api/stats", tags=["stats"], dependencies=[Depends(require_role("admin", "agent"))])
ADMIN_ONLY = {"users", "audit"}


def _card(label: str, value, note: str = "", tone: str = "default", kind: str = "count") -> dict:
    return {"label": label, "value": value, "note": note, "tone": tone, "kind": kind}


@router.get("/{page}")
def stats(page: str, user: dict = Depends(get_current_user)) -> list[dict]:
    if page not in stats_repository.QUERIES:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No stats for that page")
    if page in ADMIN_ONLY and user["role"] != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admins only")
    c = stats_repository.counts(page)
    if page == "tickets":
        # Same SLA maths as the badges and the At risk / Overdue filter.
        states = [t["sla"]["state"] for t in sla_service.with_sla(ticket_repository.list_tickets())
                  if t.get("sla")]
        overdue, at_risk = states.count("overdue"), states.count("at_risk")
        return [
            _card("Open escalations", c["escalated"], "waiting for a colleague",
                  "alert" if c["escalated"] else "default"),
            _card("Overdue", overdue, "past their SLA target", "danger" if overdue else "default"),
            _card("At risk", at_risk, "close to their target", "alert" if at_risk else "default"),
            _card("Closed this week", c["closed_week"], "last 7 days"),
        ]
    if page == "enquiries":
        return [
            _card("Conversations", c["week"], "started in the last 7 days"),
            _card("Answered by AI", c["answered_week"], "information only, no colleague needed"),
            _card("Became tickets", c["became_tickets"], "needed a colleague, last 7 days"),
            _card("Auto-closed", c["auto_closed"], "quiet for the auto-close period, last 7 days"),
        ]
    if page == "events":
        return [
            _card("Processed", c["processed"], "last 7 days"),
            _card("Skipped", c["skipped"], "last 7 days"),
            _card("Failed", c["failed"], "last 7 days", "danger" if c["failed"] else "default"),
            _card("Last email", c["last_email"], "handled by the bot", kind="ago"),
        ]
    if page == "knowledge-base":
        return [
            _card("Entries", c["entries"], "answers the bot can use"),
            _card("Sections", c["sections"], "topics"),
            _card("Changed", c["changed"], "last 30 days"),
            _card("Last change", c["last_change"], "any entry", kind="ago"),
        ]
    if page == "users":
        return [
            _card("Active", c["active"], "can sign in"),
            _card("Admins", c["admins"], "active"),
            _card("Agents", c["agents"], "active"),
            _card("Inactive", c["inactive"], "cannot sign in"),
        ]
    return [
        _card("Today", c["today"], "entries, Harare time"),
        _card("Failed logins", c["failed_logins"], "last 7 days", "danger" if c["failed_logins"] else "default"),
        _card("Changes", c["changes"], "last 7 days, logins excluded"),
        _card("People active", c["people"], "last 7 days"),
    ]

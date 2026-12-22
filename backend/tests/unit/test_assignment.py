"""Auto-assignment ranking, reminders and reassignment. No database, no email."""

from datetime import UTC, datetime, timedelta

import pytest

from app.client.gmail_client import build_email
from app.config.settings import settings
from app.service import assignment_service as svc

NOW = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)


def user(uid, seen_minutes_ago=None, open_count=0, assigned_minutes_ago=None):
    return {"id": uid, "email": f"agent{uid}@example.com", "full_name": f"Agent {uid}",
            "last_seen_at": None if seen_minutes_ago is None else NOW - timedelta(minutes=seen_minutes_ago),
            "last_assigned_at": None if assigned_minutes_ago is None else NOW - timedelta(minutes=assigned_minutes_ago),
            "open_count": open_count}


def test_online_beats_less_busy():
    ranked = svc.rank([user(1, seen_minutes_ago=None, open_count=0), user(2, seen_minutes_ago=2, open_count=3)], NOW)
    assert [u["id"] for u in ranked] == [2, 1]


def test_least_busy_then_longest_waiting():
    ranked = svc.rank([user(1, 1, open_count=2), user(2, 1, open_count=1, assigned_minutes_ago=5),
                       user(3, 1, open_count=1, assigned_minutes_ago=50), user(4, 1, open_count=1)], NOW)
    assert [u["id"] for u in ranked] == [4, 3, 2, 1]  # never assigned first, then oldest assignment


def test_online_window_is_15_minutes():
    assert svc.is_online(user(1, 14), NOW) and not svc.is_online(user(1, 16), NOW) and not svc.is_online(user(1), NOW)


@pytest.fixture
def repos(monkeypatch):
    state = {"agents": [], "admins": [], "assigned": [], "reminded": [], "audits": [], "emails": [],
             "waiting": [], "unassigned": [], "rules": {"auto_assign": True, "remind_after_minutes": 15,
                                                        "reassign_after_minutes": 30}}
    monkeypatch.setattr(svc.user_repository, "assignment_candidates",
                        lambda role: state["agents"] if role == "agent" else state["admins"])
    monkeypatch.setattr(svc.user_repository, "mark_assigned", lambda uid: None)
    monkeypatch.setattr(svc.sla_repository, "assignment_settings", lambda: state["rules"])

    def assign(ticket_id, uid, only_from="any"):
        state["assigned"].append((ticket_id, uid, only_from))
        return {"id": ticket_id}

    monkeypatch.setattr(svc.ticket_repository, "assign", assign)
    monkeypatch.setattr(svc.ticket_repository, "mark_reminded", lambda tid: state["reminded"].append(tid))
    monkeypatch.setattr(svc.ticket_repository, "waiting_assignments", lambda: state["waiting"])
    monkeypatch.setattr(svc.ticket_repository, "escalated_without_assignee", lambda: state["unassigned"])
    monkeypatch.setattr(svc, "audit", lambda *a, **k: state["audits"].append(a[1]))
    monkeypatch.setattr(svc, "send_email", lambda to, subject, body: state["emails"].append((to, subject, body)))
    monkeypatch.setattr(svc, "is_online", lambda u, now=None: svc.ONLINE_WINDOW >= (NOW - u["last_seen_at"]) if u.get("last_seen_at") else False)
    return state


def waiting(tid=7, assignee=1, assigned_ago=20, reminded_ago=None, seen_ago=None):
    return {"id": tid, "subject": "Refund", "channel": "whatsapp", "customer": "+263770000001",
            "assigned_to": assignee, "assignee_email": f"agent{assignee}@example.com",
            "assignee_name": f"Agent {assignee}", "assigned_at": NOW - timedelta(minutes=assigned_ago),
            "reminded_at": None if reminded_ago is None else NOW - timedelta(minutes=reminded_ago),
            "last_seen_at": None if seen_ago is None else NOW - timedelta(minutes=seen_ago)}


def test_admins_only_when_no_agents(repos):
    repos["admins"] = [user(9, 1)]
    assert svc.pick_agent(now=NOW)["id"] == 9
    repos["agents"] = [user(2)]
    assert svc.pick_agent(now=NOW)["id"] == 2


def test_assign_if_needed_respects_the_switch(repos):
    repos["agents"] = [user(2, 1)]
    repos["rules"]["auto_assign"] = False
    assert svc.assign_if_needed(5) is None and repos["assigned"] == []
    repos["rules"]["auto_assign"] = True
    assert svc.assign_if_needed(5)["id"] == 2
    assert repos["assigned"] == [(5, 2, None)] and repos["audits"] == ["ticket.assigned"]


def test_reminder_after_15_minutes_email_off(repos, monkeypatch):
    monkeypatch.setattr(settings, "assignment_emails", False)
    repos["waiting"] = [waiting(assigned_ago=10), waiting(tid=8, assigned_ago=16)]
    done = svc.run_due(NOW)
    assert done["reminded"] == 1 and repos["reminded"] == [8]
    assert repos["emails"] == [] and "assignment.reminder_sent" in repos["audits"]


def test_reminder_email_when_on(repos, monkeypatch):
    monkeypatch.setattr(settings, "assignment_emails", True)
    monkeypatch.setattr(settings, "dashboard_url", "http://localhost:8080/")
    repos["waiting"] = [waiting(tid=8, assigned_ago=16)]
    svc.run_due(NOW)
    (to, subject, body), = repos["emails"]
    assert to == "agent1@example.com" and subject == "Ticket #8 is waiting for you"
    assert "http://localhost:8080/tickets/8" in body and "16 min" in body


def test_online_assignee_is_left_alone(repos):
    repos["waiting"] = [waiting(tid=8, assigned_ago=60, seen_ago=3)]
    assert svc.run_due(NOW) == {"assigned": 0, "reminded": 0, "reassigned": 0}


def test_reassign_30_minutes_after_reminder(repos):
    repos["agents"] = [user(1), user(2)]
    repos["waiting"] = [waiting(tid=8, assignee=1, assigned_ago=50, reminded_ago=31)]
    assert svc.run_due(NOW)["reassigned"] == 1
    assert repos["assigned"][-1] == (8, 2, 1) and "ticket.reassigned" in repos["audits"]


def test_no_reassign_when_off_or_alone(repos):
    repos["agents"] = [user(1)]
    repos["waiting"] = [waiting(tid=8, assignee=1, assigned_ago=50, reminded_ago=31)]
    assert svc.run_due(NOW)["reassigned"] == 0  # nobody else
    repos["agents"] = [user(1), user(2)]
    repos["rules"]["reassign_after_minutes"] = 0
    assert svc.run_due(NOW)["reassigned"] == 0  # switched off


def test_sweep_assigns_unassigned(repos):
    repos["agents"] = [user(2, 1)]
    repos["unassigned"] = [{"id": 3}, {"id": 4}]
    assert svc.run_due(NOW)["assigned"] == 2


def test_build_email_is_plain_and_single_line_subject():
    email = build_email("agent@example.com", "Ticket #8\nBcc: x@example.com", "Body")
    assert email["To"] == "agent@example.com" and "\n" not in email["Subject"]
    assert email.get_content().strip() == "Body"

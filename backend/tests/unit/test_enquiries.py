"""Enquiries vs tickets: the SQL that promotes, and the services that call it. No database."""

import pytest
from fastapi import HTTPException

from app.repository import ticket_repository
from app.service import ticket_service


class FakeConn:
    def __init__(self, rowcount=1):
        self.sql, self.params, self.rowcount = [], [], rowcount

    def execute(self, sql, params=None):
        self.sql.append(sql)
        self.params.append(params)
        return self

    def fetchall(self):
        return []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def conn(monkeypatch):
    fake = FakeConn()
    monkeypatch.setattr(ticket_repository, "connect", lambda: fake)
    return fake


def test_escalation_makes_a_ticket(conn):
    ticket_repository.update_ticket(7, "escalated", "furniture")
    sql = conn.sql[0]
    assert "kind = case when %s = 'escalated' then 'ticket' else kind end" in sql
    assert conn.params[0][:4] == ("escalated",) * 4


def test_an_answer_keeps_the_kind(conn):
    # Same SQL, but 'answered' never matches the case: an enquiry stays one and a ticket stays one.
    ticket_repository.update_ticket(7, "answered", "furniture")
    assert "else kind end" in conn.sql[0] and conn.params[0][:4] == ("answered",) * 4


def test_staff_status_changes_promote(conn):
    ticket_repository.set_status(7, "escalated")
    assert ticket_repository.PROMOTE in conn.sql[0]


def test_promote_only_touches_enquiries(conn):
    assert ticket_repository.promote(7) is True
    assert "kind = 'enquiry'" in conn.sql[0] and ticket_repository.PROMOTE in conn.sql[0]
    conn.rowcount = 0
    assert ticket_repository.promote(7) is False                         # already a ticket


def test_nothing_turns_a_ticket_back():
    # No statement anywhere sets kind back to 'enquiry'.
    import inspect

    source = inspect.getsource(ticket_repository)
    assert "kind = 'enquiry'," not in source and "set kind = 'enquiry'" not in source


def test_list_filters_by_kind(conn):
    ticket_repository.list_tickets(kind="enquiry")
    assert conn.params[0] == ("enquiry", "enquiry", 500)
    ticket_repository.list_tickets(kind=None)
    assert conn.params[1] == (None, None, 500)


def test_promote_endpoint_logic(monkeypatch):
    tickets = {7: {"id": 7, "kind": "enquiry", "status": "answered"}}
    monkeypatch.setattr(ticket_service, "_ticket", lambda tid: dict(tickets[tid]))
    audits = []
    monkeypatch.setattr(ticket_service, "audit", lambda *a, **k: audits.append(a[1]))

    def promote(tid):
        if tickets[tid]["kind"] == "ticket":
            return False
        tickets[tid]["kind"] = "ticket"
        return True

    monkeypatch.setattr(ticket_service.ticket_repository, "promote", promote)
    assert ticket_service.promote(7, {"id": 1})["kind"] == "ticket"
    assert audits == ["ticket.promoted"]
    with pytest.raises(HTTPException) as error:
        ticket_service.promote(7, {"id": 1})
    assert error.value.status_code == 409


def test_staff_reply_promotes(monkeypatch):
    ticket = {"id": 7, "kind": "enquiry", "status": "answered", "channel": "email",
              "gmail_thread_id": "demo-1", "customer_email": "customer@example.com"}
    monkeypatch.setattr(ticket_service, "_ticket", lambda tid: dict(ticket))
    calls = []
    monkeypatch.setattr(ticket_service.ticket_repository, "promote", lambda tid: calls.append("promote") or True)
    monkeypatch.setattr(ticket_service.ticket_repository, "close_ticket", lambda tid, uid: calls.append("close"))
    monkeypatch.setattr(ticket_service.message_repository, "save_message", lambda *a, **k: True)
    monkeypatch.setattr(ticket_service, "audit", lambda *a, **k: None)
    monkeypatch.setattr(ticket_service.sms_service, "notify_closed", lambda *a, **k: None)
    ticket_service.reply(7, "Thanks, sorted.", {"id": 1})
    assert calls == ["promote", "close"]


def test_reply_needs_text_or_a_file(monkeypatch):
    monkeypatch.setattr(ticket_service, "_ticket", lambda tid: {"id": 7, "status": "answered", "channel": "email"})
    with pytest.raises(HTTPException) as error:
        ticket_service.reply(7, "   ", {"id": 1})
    assert error.value.status_code == 422


def test_reply_refuses_bad_files_before_sending(monkeypatch, tmp_path):
    monkeypatch.setattr(ticket_service.settings, "media_dir", str(tmp_path))
    monkeypatch.setattr(ticket_service, "_ticket", lambda tid: {"id": 7, "status": "answered", "channel": "email",
                                                                "gmail_thread_id": "demo-1"})
    monkeypatch.setattr(ticket_service, "_reply", lambda *a: pytest.fail("must not send"))
    with pytest.raises(HTTPException) as error:
        ticket_service.reply(7, "see file", {"id": 1}, files=[(b"<svg/>", "image/svg+xml", "x.svg")])
    assert error.value.status_code == 422 and "x.svg" in error.value.detail


def test_failed_send_removes_written_files(monkeypatch, tmp_path):
    monkeypatch.setattr(ticket_service.settings, "media_dir", str(tmp_path))
    monkeypatch.setattr(ticket_service, "_ticket", lambda tid: {"id": 7, "status": "answered", "channel": "email",
                                                                "gmail_thread_id": "demo-1"})

    def boom(*a):
        raise RuntimeError("Gmail down")

    monkeypatch.setattr(ticket_service, "_reply", boom)
    with pytest.raises(RuntimeError):
        ticket_service.reply(7, "see photo", {"id": 1}, files=[(b"\xff\xd8\xff\xe0" + b"\0" * 20, "image/jpeg", "a.jpg")])
    assert not list(tmp_path.rglob("*.jpg"))

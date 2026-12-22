"""SMS notifications: templates, when they are sent, once per close. Twilio is stubbed."""

from datetime import UTC, datetime

import pytest

from app.config.settings import settings
from app.service import sms_service

PHONE = "+263771234567"
TICKET = {"id": 42, "customer_phone": PHONE, "closed_at": datetime(2026, 12, 23, 9, tzinfo=UTC)}


@pytest.fixture
def sms(monkeypatch):
    monkeypatch.setattr(settings, "sms_enabled", True)
    monkeypatch.setattr(settings, "twilio_account_sid", "AC_test")
    monkeypatch.setattr(settings, "twilio_auth_token", "token")
    monkeypatch.setattr(settings, "twilio_sms_from", "+15550001111")
    monkeypatch.setattr(settings, "allowed_phones", [PHONE])
    sent, claimed, audits = [], set(), []

    def claim(ticket_id, kind, closed_at, to_phone, body):
        key = (ticket_id, kind, closed_at)
        if key in claimed:
            return None
        claimed.add(key)
        return len(claimed)

    monkeypatch.setattr(sms_service.sms_repository, "claim", claim)
    monkeypatch.setattr(sms_service.sms_repository, "mark_sent", lambda *a: None)
    monkeypatch.setattr(sms_service.sms_repository, "mark_failed", lambda *a: None)
    monkeypatch.setattr(sms_service, "audit", lambda *a, **k: audits.append(a[1]))
    monkeypatch.setattr(sms_service.twilio_client, "send_sms",
                        lambda to, body: sent.append((to, body)) or {"sid": f"SM{len(sent)}", "status": "queued"})
    return {"sent": sent, "audits": audits}


def test_templates_say_replies_are_not_read():
    closed = sms_service.message(TICKET, "closed")
    expired = sms_service.message(TICKET, "expired", 7)
    assert "#42 is now closed" in closed and "#42 was closed after 7 days" in expired
    for text in (closed, expired):
        assert text.endswith("replies are not read.")
        assert len(text) <= 320  # two SMS segments at most
        assert "http" not in text


def test_sent_once_per_close(sms):
    assert sms_service.notify_closed(TICKET, "closed") == "sent"
    assert sms_service.notify_closed(TICKET, "closed") == "duplicate"
    assert len(sms["sent"]) == 1 and sms["sent"][0][0] == PHONE
    assert sms["audits"] == ["sms.sent"]
    # A later close (reopened, closed again) is a new close and gets its own text.
    again = {**TICKET, "closed_at": datetime(2026, 12, 30, tzinfo=UTC)}
    assert sms_service.notify_closed(again, "closed") == "sent"


def test_skipped_without_phone_or_when_disabled(sms, monkeypatch):
    assert sms_service.notify_closed({**TICKET, "customer_phone": None}) == "skipped"
    assert sms_service.notify_closed({**TICKET, "customer_phone": "+263770000000"}) == "skipped"
    monkeypatch.setattr(settings, "sms_enabled", False)
    assert sms_service.notify_closed(TICKET) == "skipped"
    assert sms["sent"] == []


def test_failure_is_recorded_not_raised(sms, monkeypatch):
    def boom(to, body):
        raise sms_service.twilio_client.TwilioError("unverified number", 21608)
    monkeypatch.setattr(sms_service.twilio_client, "send_sms", boom)
    assert sms_service.notify_closed(TICKET, "expired", 7) == "failed"
    assert sms["audits"] == ["sms.failed"]

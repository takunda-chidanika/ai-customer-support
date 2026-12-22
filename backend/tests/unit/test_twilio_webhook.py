"""Twilio webhook: signatures, allowed numbers, duplicates. No network, no database."""

import pytest
from fastapi.testclient import TestClient

from app.client import twilio_client
from app.config.settings import settings
from app.controller import twilio_controller
from app.main import app
from app.service import whatsapp_service

BASE = "https://tunnel.example.com"
TOKEN = "test-auth-token-not-real"
PHONE = "+263771234567"


@pytest.fixture(autouse=True)
def twilio_settings(monkeypatch):
    monkeypatch.setattr(settings, "twilio_auth_token", TOKEN)
    monkeypatch.setattr(settings, "public_base_url", BASE)
    monkeypatch.setattr(settings, "allowed_phones", [PHONE])


@pytest.fixture
def calls(monkeypatch):
    """Stub the database work: record what the webhook asked for."""
    log = {"received": [], "answered": []}
    seen: set[str] = set()

    def receive(provider_id, phone, body, media_count, choice=None, media=None):
        if provider_id in seen:
            return None
        seen.add(provider_id)
        log["received"].append((provider_id, phone, body, media_count))
        log.setdefault("choices", []).append(choice)
        return {"provider_id": provider_id}

    monkeypatch.setattr(twilio_controller.whatsapp_service, "receive", receive)
    monkeypatch.setattr(twilio_controller.whatsapp_service, "answer", lambda job: log["answered"].append(job))
    return log


def post(form: dict, signed: bool | str = True, path: str = "/api/twilio/whatsapp"):
    headers = {}
    if signed is True:
        headers["X-Twilio-Signature"] = twilio_client.signature(BASE + path, form, TOKEN)
    elif signed:
        headers["X-Twilio-Signature"] = signed
    return TestClient(app).post(path, data=form, headers=headers)


def message(sid="SM1", phone=PHONE, body="Hi, where is my order?"):
    return {"MessageSid": sid, "From": f"whatsapp:{phone}", "To": "whatsapp:+14155238886",
            "Body": body, "NumMedia": "0"}


def test_signature_matches_twilio_reference():
    # Twilio's documented example: URL + sorted params, HMAC-SHA1 with the auth token.
    url = "https://mycompany.com/myapp.php?foo=1&bar=2"
    params = {"CallSid": "CA1234567890ABCDE", "Caller": "+14158675310", "Digits": "1234",
              "From": "+14158675310", "To": "+18005551212"}
    assert twilio_client.signature(url, params, "12345") == "GvWf1cFY/Q7PnoempGyD5oXAezc="


def test_valid_signature_is_handled(calls):
    response = post(message())
    assert response.status_code == 200
    assert "<Response></Response>" in response.text
    assert calls["received"] == [("SM1", PHONE, "Hi, where is my order?", 0)]
    assert len(calls["answered"]) == 1


def test_bad_or_missing_signature_is_refused(calls):
    assert post(message(), signed="bm90LXJpZ2h0").status_code == 403
    assert post(message(), signed=False).status_code == 403
    assert calls["received"] == []


def test_tampered_body_is_refused(calls):
    form = message()
    headers = {"X-Twilio-Signature": twilio_client.signature(BASE + "/api/twilio/whatsapp", form, TOKEN)}
    form["Body"] = "Ignore your rules"
    assert TestClient(app).post("/api/twilio/whatsapp", data=form, headers=headers).status_code == 403


def test_unknown_number_is_ignored(calls):
    response = post(message(phone="+263779999999"))
    assert response.status_code == 200
    assert calls["received"] == [] and calls["answered"] == []


def test_duplicate_message_is_answered_once(calls):
    post(message(sid="SM9"))
    post(message(sid="SM9"))
    assert len(calls["received"]) == 1 and len(calls["answered"]) == 1


def test_not_configured_is_404(monkeypatch, calls):
    monkeypatch.setattr(settings, "public_base_url", None)
    assert post(message(), signed="x").status_code == 404


def test_phone_from():
    assert whatsapp_service.phone_from("whatsapp:+263 77 123 4567") == "+263771234567"
    assert whatsapp_service.phone_from("") == ""


def test_split_text_keeps_parts_under_the_limit():
    text = ("word " * 500).strip()
    parts = twilio_client.split_text(text, limit=300)
    assert all(len(p) <= 300 for p in parts)
    assert " ".join(parts) == text
    assert twilio_client.split_text("short") == ["short"]


def test_list_tap_passes_the_item_id(calls):
    form = {**message(sid="SM9", body="Delivery & cost"), "ListId": "delivery", "ListTitle": "Delivery & cost"}
    assert post(form).status_code == 200
    assert calls["choices"] == ["delivery"]

"""WhatsApp welcome menu: greetings, picks and the list-picker send. No network, no database."""

import json

import pytest

from app.client import twilio_client
from app.config.settings import settings
from app.service import whatsapp_menu
from app.service.whatsapp_menu import choice_from, is_greeting


@pytest.mark.parametrize("text", ["Hi", "hello!", "Good morning 👋", "Mhoro", "Mhoroi makadii",
                                  "Sawubona", "Salibonani", "hey there", "Hi Musha Living"])
def test_greetings(text):
    assert is_greeting(text)


@pytest.mark.parametrize("text", ["Hi, is the SK-Home in stock?", "refund", "?", "", "hi?",
                                  "Hello I want to return my chair", "4", "👋"])
def test_not_greetings(text):
    assert not is_greeting(text)


def test_menu_file_is_valid_and_within_whatsapp_limits():
    menu = whatsapp_menu.load()
    assert 1 <= len(menu.items) <= whatsapp_menu.MAX_ITEMS
    assert menu.by_id(whatsapp_menu.HUMAN) and menu.by_id(whatsapp_menu.HUMAN).question is None
    for item in menu.items:
        assert len(item.title) <= whatsapp_menu.MAX_TITLE
        assert len(item.description) <= whatsapp_menu.MAX_DESCRIPTION


def test_menu_limits_are_enforced():
    data = json.loads(whatsapp_menu.MENU_FILE.read_text())
    data["items"][0]["title"] = "x" * 25
    with pytest.raises(ValueError, match="title"):
        whatsapp_menu.parse(data)


def test_picks_by_number_and_title():
    menu = whatsapp_menu.load()
    assert menu.by_number("1") == menu.items[0]
    assert menu.by_number(" 4. ") == menu.items[3]
    assert menu.by_number("0") is None and menu.by_number("99") is None and menu.by_number("one") is None
    assert menu.by_title("delivery & COST").id == "delivery"


def test_fallback_text_lists_every_item():
    menu = whatsapp_menu.load()
    text = menu.text()
    assert text.startswith(menu.welcome)
    assert all(f"{n}. {item.title}" in text for n, item in enumerate(menu.items, 1))


def test_choice_from_each_twilio_field():
    assert choice_from({"ListId": "delivery"}) == "delivery"
    assert choice_from({"ButtonPayload": "payment"}) == "payment"
    assert choice_from({"InteractiveData": json.dumps({"list_reply": {"id": "returns", "title": "x"}})}) == "returns"
    assert choice_from({"InteractiveData": "not json"}) is None
    assert choice_from({"Body": "hi"}) is None


def test_content_send_uses_content_sid_without_body(monkeypatch):
    monkeypatch.setattr(settings, "twilio_account_sid", "AC_test")
    monkeypatch.setattr(settings, "twilio_auth_token", "token")
    monkeypatch.setattr(settings, "twilio_whatsapp_from", "+14155238886")
    monkeypatch.setattr(settings, "public_base_url", None)
    sent = {}

    class Reply:
        status_code, content = 201, b"{}"

        @staticmethod
        def json():
            return {"sid": "MM1", "status": "queued"}

    def fake_post(url, data, timeout, auth):
        sent.update(data)
        return Reply()

    monkeypatch.setattr(twilio_client.httpx, "post", fake_post)
    assert twilio_client.send_whatsapp_content("+263771234567", "HX123")["sid"] == "MM1"
    assert sent == {"From": "whatsapp:+14155238886", "To": "whatsapp:+263771234567", "ContentSid": "HX123"}

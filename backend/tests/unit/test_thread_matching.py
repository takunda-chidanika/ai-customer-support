"""Thread helpers: subject matching, reply references, and what a thread sync saves."""

import pytest

from app.service import thread_sync_service
from app.util.email_parsing import normalize_subject, referenced_ids

OWN = "support@example.com"
CUSTOMER = "customer@example.com"


@pytest.fixture(autouse=True)
def allow_test_customer(monkeypatch):
    monkeypatch.setattr(thread_sync_service, "is_allowed_sender", lambda sender: sender == CUSTOMER)


def test_normalize_subject_strips_reply_prefixes():
    assert normalize_subject("RE: Fwd:  Order   ML-30115") == "order ml-30115"
    assert normalize_subject("Re[2]: re: Where is my order?") == "where is my order?"
    assert normalize_subject("FW: AW: Sv: Hinges") == "hinges"
    assert normalize_subject("Return policy") == "return policy"  # "Re" inside a word stays
    assert normalize_subject("") == ""


def test_referenced_ids_newest_first_without_duplicates():
    headers = {"references": "<a@x> <b@x>", "in-reply-to": "<b@x>"}
    assert referenced_ids(headers) == ["<b@x>", "<a@x>"]
    assert referenced_ids({}) == []


def _message(id_, sender, labels=(), extra=None):
    headers = [{"name": "From", "value": sender}, {"name": "Message-ID", "value": f"<{id_}@mail>"}]
    for name, value in (extra or {}).items():
        headers.append({"name": name, "value": value})
    return {"id": id_, "threadId": "t1", "labelIds": list(labels), "internalDate": "1766300000000",
            "payload": {"mimeType": "text/plain", "headers": headers, "body": {}}, "snippet": id_}


def test_classify():
    classify = thread_sync_service.classify
    assert classify(_message("1", f"Tino <{CUSTOMER}>"), OWN) == ("in", "customer")
    assert classify(_message("2", f"Support <{OWN}>", ["SENT"]), OWN) == ("out", "gmail")
    assert classify(_message("3", "alias@example.com", ["SENT"]), OWN) == ("out", "gmail")
    assert classify(_message("4", CUSTOMER, extra={"Auto-Submitted": "auto-replied"}), OWN) is None
    assert classify(_message("5", CUSTOMER, extra={"Precedence": "bulk"}), OWN) is None
    assert classify(_message("6", "stranger@example.org"), OWN) is None


def test_sync_thread_saves_new_messages_once(monkeypatch):
    saved: dict[str, dict] = {"1": {"source": "customer"}, "2": {"source": "assistant"}}

    def fake_save(ticket_id, gmail_id, direction, sender, body, sent_by=None, **kw):
        if gmail_id in saved:
            return False
        saved[gmail_id] = {"direction": direction, **kw}
        return True

    audits = []
    monkeypatch.setattr(thread_sync_service.message_repository, "save_message", fake_save)
    monkeypatch.setattr(thread_sync_service, "audit", lambda *a, **k: audits.append(a))
    thread = {"id": "t1", "messages": [
        _message("1", CUSTOMER),
        _message("2", OWN, ["SENT"]),            # the assistant's reply, already saved
        _message("3", OWN, ["SENT"]),            # a colleague's reply typed in Gmail
        _message("4", "mailer@example.com", extra={"Auto-Submitted": "auto-replied"}),
    ]}
    assert thread_sync_service.sync_thread(7, thread, OWN) == {"customer": 0, "gmail": 1}
    assert saved["3"]["direction"] == "out"
    assert saved["3"]["source"] == "gmail" and saved["3"]["rfc_message_id"] == "<3@mail>"
    assert saved["3"]["at"].year == 2025
    assert "4" not in saved
    # Running it again adds nothing and audits nothing more.
    assert thread_sync_service.sync_thread(7, thread, OWN) == {"customer": 0, "gmail": 0}
    assert len(audits) == 1

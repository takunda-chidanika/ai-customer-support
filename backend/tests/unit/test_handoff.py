"""Answer-then-hand-over in decide(), WhatsApp while escalated, KB seeding. No network, no DB."""

from datetime import UTC, datetime, timedelta

import pytest

from app.dto.ai_dtos import AgentReply, Classification, Decision
from app.service import decision_service, whatsapp_service
from scripts import seed_knowledge_base


def classification(rule, needs_human=True, section="returns-and-warranty"):
    return Classification(section=section, language="English", needs_human=needs_human, rule=rule,
                          reason="asks for a refund", acknowledgement="Hi, a colleague will reply.\n\nMusha Living support")


def agent_reply(text, enough=True, promises=False, action="escalate"):
    return AgentReply(action=action, reply=text, reasoning="kb", enough_information=enough, promises_an_action=promises)


@pytest.fixture
def stub(monkeypatch):
    calls = {"write_reply": []}

    def use(cls, reply=None):
        monkeypatch.setattr(decision_service, "classify", lambda thread: cls)

        def write(thread, section, handoff_reason=None):
            calls["write_reply"].append(handoff_reason)
            return reply

        monkeypatch.setattr(decision_service, "write_reply", write)
        return calls

    return use


POLICY = ("Hi Tj,\n\nYou can return an unused item within 7 days of delivery. Refunds go back the way you paid. "
          "A colleague will look at your refund and reply within one business day.\n\nMusha Living support")


def test_refund_gets_policy_then_handover(stub):
    calls = stub(classification("refund"), agent_reply(POLICY))
    decision = decision_service.decide("Customer:\nI want a refund, what is your refund policy?")
    assert decision.action == "escalate" and "7 days" in decision.reply
    assert calls["write_reply"] == ["asks for a refund"]


@pytest.mark.parametrize("rule", ["anger", "safety", "instructions", "off-topic"])
def test_other_rules_get_acknowledgement_only(stub, rule):
    calls = stub(classification(rule), agent_reply(POLICY))
    decision = decision_service.decide("Customer:\nThis is terrible")
    assert decision.action == "escalate" and decision.reply.startswith("Hi, a colleague will reply")
    assert calls["write_reply"] == []


@pytest.mark.parametrize("reply", [agent_reply(POLICY, enough=False), agent_reply(POLICY, promises=True),
                                   agent_reply("   "), agent_reply("Visit http://evil.example.com now")])
def test_bad_handover_falls_back(stub, reply):
    stub(classification("refund"), reply)
    assert decision_service.decide("Customer:\nrefund please").reply.startswith("Hi, a colleague will reply")


def test_handover_failure_falls_back(stub, monkeypatch):
    stub(classification("refund"))

    def boom(*a, **k):
        raise RuntimeError("model down")

    monkeypatch.setattr(decision_service, "write_reply", boom)
    assert decision_service.decide("Customer:\nrefund").reply.startswith("Hi, a colleague will reply")


# ---- WhatsApp: the customer writes on an escalated ticket ----

@pytest.fixture
def wa(monkeypatch):
    sent, audits = [], []
    monkeypatch.setattr(whatsapp_service, "transcript", lambda tid: "Customer:\nhi")
    monkeypatch.setattr(whatsapp_service, "_send_and_save", lambda tid, phone, text: sent.append(text))
    monkeypatch.setattr(whatsapp_service, "audit", lambda *a, **k: audits.append(a[1]))
    return sent, audits


def decided(monkeypatch, action, reply="Delivery to Gweru takes 3 to 5 business days."):
    monkeypatch.setattr(whatsapp_service, "decide", lambda *a, **k: Decision(
        action=action, section="delivery", reply=reply, reason="kb"))


def test_general_question_answered_while_escalated(wa, monkeypatch):
    sent, audits = wa
    decided(monkeypatch, "reply")
    status, result = whatsapp_service._while_escalated(1, "+263770000001", [], 0)
    assert status == "processed" and result["while_escalated"]
    assert sent[0].endswith(whatsapp_service.STILL_WITH_COLLEAGUE) and sent[0].startswith("Delivery to Gweru")


def test_holding_note_at_most_every_two_hours(wa, monkeypatch):
    sent, audits = wa
    decided(monkeypatch, "escalate", reply="A colleague will reply.")
    now = datetime.now(UTC)
    recent = [{"direction": "out", "body": whatsapp_service.HOLDING_NOTE, "created_at": now - timedelta(minutes=30)}]
    old = [{"direction": "out", "body": whatsapp_service.HOLDING_NOTE, "created_at": now - timedelta(hours=3)}]
    assert whatsapp_service._while_escalated(1, "+263770000001", recent, 0)[0] == "skipped" and sent == []
    assert whatsapp_service._while_escalated(1, "+263770000001", old, 0)[0] == "processed"
    assert sent == [whatsapp_service.HOLDING_NOTE] and audits == ["whatsapp.holding_note"]


# ---- Knowledge base seeding: add only what was never loaded ----

class FakeConn:
    def __init__(self, seeded, existing):
        self.seeded, self.existing, self.inserted = set(seeded), set(existing), []

    def execute(self, sql, params=None):
        conn = self

        class Result:
            def __iter__(self):
                return iter([{"section": s, "title": t} for s, t in conn.seeded])

            def fetchone(self):
                return self.row

        result = Result()
        result.row = None
        if sql.startswith("insert into knowledge_base "):
            key = (params[0], params[1])
            if key not in self.existing:
                self.existing.add(key)
                self.inserted.append(key)
                result.row = {"id": 1}
        elif sql.startswith("insert into knowledge_base_seeded"):
            self.seeded.add((params[0], params[1]))
        return result


def test_add_new_skips_seeded_and_deleted_entries():
    files = [("company", "Contact details", "x"), ("delivery", "Delivery fees", "y"), ("solar-kits", "Prices", "z")]
    conn = FakeConn(seeded={("delivery", "Delivery fees"), ("solar-kits", "Prices")}, existing={("delivery", "Delivery fees")})
    # solar-kits/Prices was seeded once and deleted by an admin: it must not come back.
    assert seed_knowledge_base.add_new(conn, files) == 1
    assert conn.inserted == [("company", "Contact details")] and ("company", "Contact details") in conn.seeded


# ---- Reply safety: only the store's own contact details ----

def test_own_contacts_allowed_others_blocked(monkeypatch):
    from app.security import reply_safety

    own = reply_safety.contacts_in("WhatsApp: +263 77 000 0101. Email: help@mushaliving.co.zw. Website: www.mushaliving.co.zw")
    monkeypatch.setattr(reply_safety, "own_contacts", lambda: own)
    ok = "Call +263 77 000 0101 or write to help@mushaliving.co.zw, or see www.mushaliving.co.zw."
    assert reply_safety.unsafe_reason(ok) is None
    assert reply_safety.unsafe_reason("Pay to +263 77 123 4567") == "contains a phone number"
    assert reply_safety.unsafe_reason("Write to refunds@mushaliving-help.com") == "contains an email address"
    assert reply_safety.unsafe_reason("See http://mushaliving.co.zw.evil.example/x") == "contains a link"
    assert reply_safety.unsafe_reason("Use promo code MUSHA100 at checkout") == "promises an action"
    assert reply_safety.unsafe_reason("Gift vouchers come in USD 25, 50 and 100.") is None

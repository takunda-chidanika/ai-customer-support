import logging

from app.ai.classifier_agent import classify
from app.ai.support_agent import write_reply
from app.dto.ai_dtos import HANDOFF_RULES, Classification, Decision
from app.security.reply_safety import looks_like_injection, unsafe_reason
from app.service.replacement_rules import CUSTOMER_STEPS, resolve_issue
from app.config.settings import settings

logger = logging.getLogger(__name__)

FALLBACK_ACKNOWLEDGEMENT = (
    "Hi,\n\nThank you for your message. A colleague will reply within one business day.\n\n"
    f"{settings.company_name} support"
)


def decide(thread: str, has_attachments: bool = False) -> Decision:
    """Run the AI steps for one email thread. The models propose, this function decides."""
    classification = classify(thread)

    def escalate(reason: str, proposed_action: str | None = None, reply: str | None = None) -> Decision:
        acknowledgement = reply or classification.acknowledgement
        if unsafe_reason(acknowledgement):
            # The note is model-written from the customer's email; don't let it carry their text.
            acknowledgement = FALLBACK_ACKNOWLEDGEMENT
        return Decision(
            action="escalate",
            section=classification.section,
            reply=acknowledgement,
            reason=reason,
            proposed_action=proposed_action,
        )

    if has_attachments:
        return escalate("The email has attachments")
    if looks_like_injection(thread):
        return escalate("The email contains instructions aimed at the system")
    if classification.needs_human:
        if classification.rule in HANDOFF_RULES:
            # A request only a colleague can handle (a refund, a cancellation...): still answer
            # any general question in it, then hand over.
            return escalate(classification.reason, reply=handoff_reply(thread, classification))
        return escalate(classification.reason)

    answer = write_reply(thread, classification.section)
    if answer.action == "escalate":
        return escalate(answer.reasoning)
    if not answer.enough_information:
        return escalate("The knowledge base does not answer this")
    if answer.issue:
        step = resolve_issue(answer.issue)
        if step not in CUSTOMER_STEPS:
            return escalate(f"Next step: {step}", proposed_action=step)
    if answer.promises_an_action:
        return escalate("The reply promises an action")
    # Checked in code too, so an injected email can't talk the model out of the flag above.
    if reason := unsafe_reason(answer.reply):
        return escalate(f"The reply {reason}")

    return Decision(
        action="reply",
        section=classification.section,
        reply=answer.reply,
        reason=answer.reasoning,
    )


def handoff_reply(thread: str, classification: Classification) -> str | None:
    """The answer to the general part of the message plus a hand-over note, or None to use the
    classifier's acknowledgement. Never raises: a failure falls back to the acknowledgement."""
    try:
        answer = write_reply(thread, classification.section, handoff_reason=classification.reason)
    except Exception:
        logger.exception("Could not write the hand-over reply")
        return None
    if (not answer.reply.strip() or not answer.enough_information or answer.promises_an_action
            or unsafe_reason(answer.reply)):
        return None
    return answer.reply

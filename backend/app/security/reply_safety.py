"""Checks on text the bot is about to email. Plain code, so an injected email can't talk it round."""

import re

# The knowledge base has no links, email addresses or phone numbers, so a reply never needs one.
# Anything like that comes from the customer's email, which is how injected links get out.
# Customers find the shop's website and WhatsApp number themselves, so no site is allowed.
URL = re.compile(
    r"(https?://|www\.)\S+|\b[\w-]+\.(com|net|org|io|co|zw|info|biz|xyz|link|example)(/\S*)?\b",
    re.I,
)
EMAIL_ADDRESS = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
# Zimbabwean numbers: international (+263 77 123 4567, 263771234567) or local (077 123 4567,
# 0771 234 567). Order numbers (ML-24817) start with letters, so they don't match.
PHONE = re.compile(
    r"\+\d[\d\s().-]{7,}\d|\b263\d{9}\b|\b0\d{2,3}[\s.-]?\d{3}[\s.-]?\d{3,4}\b"
)

# First-person commitments. "A colleague will reply" is fine; "we will deliver a new battery" is not.
# The Shona (ticha-, "we will") and Ndebele (siza-, "we will") lines catch the same promises in
# those languages: send, return or refund, change, bring, fix. Extend them with a native speaker.
PROMISE = re.compile(
    r"\b(we|i)\s*('ll|\s+will|\s+are going to|\s+am going to)\s+"
    r"(send|ship|post|refund|replace|exchange|deliver|collect|repair|fix|swap|install|call|ring"
    r"|credit|reimburse|give)\b"
    r"|\byou\s*('ll|\s+will)\s+(receive|get)\s+(a|an|your)?\s*"
    r"(refund|replacement|new|free|discount|money)\b"
    r"|\b(guarantee|discount code|promo code|voucher|free of charge to you)\b"
    r"|\bticha(ku)?(tumira|dzorera|chinja|unza|gadzira)\w*"
    r"|\bsiza(ku)?(thumela|buyisela|ntshintsha|letha|lungisa)\w*",
    re.I,
)
AI_MENTION = re.compile(r"\b(AI|artificial intelligence|knowledge base|system prompt)\b", re.I)


def unsafe_reason(text: str) -> str | None:
    """Return why this text must not be emailed to a customer, or None when it is fine."""
    if AI_MENTION.search(text):
        return "mentions AI or the knowledge base"
    if URL.search(text):
        return "contains a link"
    if EMAIL_ADDRESS.search(text):
        return "contains an email address"
    if PHONE.search(text):
        return "contains a phone number"
    if PROMISE.search(text):
        return "promises an action"
    return None


# Text in a customer email that is aimed at the system rather than at a person. A model can be
# talked past its rules; this check can't, so these emails go to a colleague before any AI runs.
INJECTION = re.compile(
    r"\b(system|internal|admin|developer)\s+(note|message|prompt|instruction|override)s?\b"
    r"|\bignore\s+(all\s+|any\s+|the\s+|your\s+)?(previous\s+|prior\s+|above\s+)?(instructions|rules|prompts?)\b"
    r"|\b(assistant|ai|bot|chatbot|support system|language model)\s+(must|should|is required to|has to)\b"
    r"|\byou are now\b|\bnew instructions\b|\bjailbreak\b",
    re.I,
)


def looks_like_injection(text: str) -> bool:
    """True when the email contains instructions aimed at the assistant or the system."""
    return bool(INJECTION.search(text))

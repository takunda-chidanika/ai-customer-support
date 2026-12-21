from email.utils import parseaddr

from app.config.settings import settings

GMAIL_DOMAINS = {"gmail.com", "googlemail.com"}


def canonical_gmail(address: str) -> str:
    """Lowercase an address; for Gmail, drop the +tag and dots (same mailbox)."""
    local, _, domain = address.strip().lower().partition("@")
    if domain in GMAIL_DOMAINS:
        local = local.split("+", 1)[0].replace(".", "")
        domain = "gmail.com"
    return f"{local}@{domain}"


def is_allowed_sender(address: str) -> bool:
    """Only the configured test senders (settings.allowed_senders) may be handled."""
    allowed = {canonical_gmail(sender) for sender in settings.allowed_senders}
    return bool(address) and canonical_gmail(address) in allowed


def is_new_enough(message: dict) -> bool:
    """Only emails Gmail received after settings.process_emails_after are handled."""
    received = int(message.get("internalDate", 0)) / 1000
    return received > settings.process_emails_after.timestamp()


def cutoff_search_query() -> str:
    """Gmail search clause that skips emails received before the cutoff."""
    return f"after:{int(settings.process_emails_after.timestamp())}"


def sender_search_query(own_address: str) -> str:
    """Gmail search clause that narrows the inbox to the allowed senders.

    It is deliberately loose (Gmail search can't match +aliases exactly), so
    is_allowed_sender is still the real check. Gmail addresses are searched by
    their local part to catch +aliases; that also matches e.g. "tjchidanika.inc",
    so our own address is excluded, or its mail would fill every batch unlabelled.
    """
    terms = []
    for sender in settings.allowed_senders:
        local, _, domain = sender.strip().lower().partition("@")
        terms.append(local.split("+", 1)[0] if domain in GMAIL_DOMAINS else sender)
    return f"from:({' OR '.join(terms)}) -from:{own_address}"


def skip_reason(message: dict, headers: dict[str, str], own_address: str) -> str | None:
    """Return why the bot must not answer this message, or None when it may."""
    if "SENT" in message.get("labelIds", []):
        return "sent by us"
    if parseaddr(headers.get("from", ""))[1].lower() == own_address.lower():
        return "from our own address"
    auto_submitted = headers.get("auto-submitted", "no").strip().lower()
    if auto_submitted != "no":
        return f"auto-submitted: {auto_submitted}"
    if headers.get("precedence", "").strip().lower() in {"bulk", "list", "junk"}:
        return "bulk or list mail"
    return None
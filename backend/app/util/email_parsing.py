"""Read Gmail API message and thread dicts. No network calls."""

import base64
import re
from datetime import datetime, timezone

from app.config.settings import settings


def get_headers(message: dict) -> dict[str, str]:
    return {h["name"].lower(): h["value"] for h in message["payload"].get("headers", [])}


def get_body(message: dict) -> str:
    def find_text(part: dict) -> str:
        data = part.get("body", {}).get("data")
        if part.get("mimeType") == "text/plain" and data:
            return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")
        for child in part.get("parts", []):
            if text := find_text(child):
                return text
        return ""

    return find_text(message["payload"]) or message.get("snippet", "")


def has_attachments(message: dict) -> bool:
    def walk(part: dict) -> bool:
        return bool(part.get("filename")) or any(walk(p) for p in part.get("parts", []))

    return walk(message["payload"])


def attachment_parts(message: dict) -> list[dict]:
    """The message's files: {filename, mime_type, attachment_id or data (base64url), size}."""
    found = []

    def walk(part: dict) -> None:
        body = part.get("body", {})
        if part.get("filename") and (body.get("attachmentId") or body.get("data")):
            found.append({"filename": part["filename"], "mime_type": part.get("mimeType", ""),
                          "attachment_id": body.get("attachmentId"), "data": body.get("data"),
                          "size": body.get("size", 0)})
        for child in part.get("parts", []):
            walk(child)

    walk(message["payload"])
    return found


def strip_quoted(text: str) -> str:
    """Drop the quoted earlier messages that mail clients add below a reply."""
    lines = []
    for line in text.splitlines():
        if line.startswith("On ") and line.rstrip().endswith("wrote:"):
            break
        if not line.startswith(">"):
            lines.append(line)
    return "\n".join(lines).strip()


def format_thread(thread: dict, own_address: str) -> str:
    """Render a Gmail thread as plain text, oldest message first."""
    first = get_headers(thread["messages"][0])
    parts = [f"Subject: {first.get('subject', '')}"]
    for message in thread["messages"]:
        sender = get_headers(message).get("from", "")
        role = f"{settings.company_name} support" if own_address.lower() in sender.lower() else "Customer"
        parts.append(f"{role} ({sender}):\n{strip_quoted(get_body(message))}")
    return "\n\n".join(parts)


_REPLY_PREFIX = re.compile(r"^\s*((re|fwd?|aw|sv|tr)\s*(\[\d+\])?\s*:\s*)+", re.IGNORECASE)


def normalize_subject(subject: str) -> str:
    """The subject without Re:/Fwd: prefixes, case or extra spaces: 'RE: Fwd:  Order 12' -> 'order 12'."""
    return " ".join(_REPLY_PREFIX.sub("", subject or "").split()).lower()


def referenced_ids(headers: dict[str, str]) -> list[str]:
    """Message-IDs this email answers, from In-Reply-To and References, newest first."""
    found = re.findall(r"<[^<>\s]+>", f"{headers.get('references', '')} {headers.get('in-reply-to', '')}")
    seen: list[str] = []
    for message_id in reversed(found):
        if message_id not in seen:
            seen.append(message_id)
    return seen


def sent_at(message: dict) -> datetime | None:
    """When Gmail received or sent the message (internalDate is milliseconds since 1970)."""
    millis = message.get("internalDate")
    return datetime.fromtimestamp(int(millis) / 1000, tz=timezone.utc) if millis else None

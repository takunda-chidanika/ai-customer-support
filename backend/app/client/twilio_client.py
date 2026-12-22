"""Twilio REST client: the only module that talks to Twilio (WhatsApp and SMS).

Plain HTTPS with httpx; no Twilio SDK needed. Webhook signatures are checked the way Twilio
documents it: HMAC-SHA1 of the URL followed by every POST field (sorted by name) as name+value,
keyed with the auth token, base64-encoded.
"""

import base64
import hashlib
import hmac
from urllib.parse import urlsplit

import httpx

from app.config.settings import settings

API = "https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
MAX_WHATSAPP = 1600   # Twilio's limit for one WhatsApp message body
MAX_SMS = 480         # three SMS segments at most; templates stay far below


class TwilioError(Exception):
    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


def signature(url: str, form: dict[str, str], auth_token: str) -> str:
    payload = url + "".join(f"{key}{form[key]}" for key in sorted(form))
    digest = hmac.new(auth_token.encode(), payload.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def is_valid_signature(url: str, form: dict[str, str], given: str | None) -> bool:
    if not given or not settings.twilio_auth_token:
        return False
    return hmac.compare_digest(signature(url, form, settings.twilio_auth_token), given)


def split_text(text: str, limit: int = MAX_WHATSAPP) -> list[str]:
    """Split long text into parts under the limit, at paragraph, line or word breaks."""
    text = text.strip()
    parts = []
    while len(text) > limit:
        cut = max(text.rfind("\n\n", 0, limit), text.rfind("\n", 0, limit), text.rfind(" ", 0, limit))
        if cut <= 0:
            cut = limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        parts.append(text)
    return parts


def status_callback_url() -> str | None:
    return f"{settings.public_base_url.rstrip('/')}/api/twilio/status" if settings.public_base_url else None


def _send(sender: str, to: str, body: str | None, extra: dict[str, str] | None = None) -> dict:
    data = {"From": sender, "To": to, **(extra or {})}
    if body is not None:
        data["Body"] = body
    if callback := status_callback_url():
        data["StatusCallback"] = callback
    response = httpx.post(
        API.format(sid=settings.twilio_account_sid), data=data, timeout=20,
        auth=(settings.twilio_account_sid, settings.twilio_auth_token),
    )
    payload = response.json() if response.content else {}
    if response.status_code >= 400:
        raise TwilioError(payload.get("message") or f"Twilio error {response.status_code}",
                          payload.get("code"))
    return payload


def send_whatsapp(to_phone: str, body: str, media_urls: list[str] | None = None) -> list[dict]:
    """Send a WhatsApp message (split if long), then one message per file. Twilio downloads each
    file from its (signed, expiring) URL. Returns Twilio's message records, text first."""
    if not settings.whatsapp_ready:
        raise TwilioError("WhatsApp is not set up (TWILIO_* settings)")
    to = f"whatsapp:{to_phone}"
    sent = [_send(_whatsapp_sender(), to, part) for part in split_text(body)] if body.strip() else []
    for url in media_urls or []:
        sent.append(_send(_whatsapp_sender(), to, None, {"MediaUrl": url}))
    return sent


def is_twilio_media_url(url: str) -> bool:
    """Only files on Twilio's own API, for our own account: never fetch an address a webhook names
    unless it is exactly Twilio's (so a forged field can't make us call other servers)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (parts.scheme == "https" and parts.hostname == "api.twilio.com" and parts.port is None
            and not parts.username and not parts.password
            and parts.path.startswith(f"/2010-04-01/Accounts/{settings.twilio_account_sid}/Messages/")
            and "/Media/" in parts.path)


def download_media(url: str, max_bytes: int) -> tuple[bytes, str]:
    """Fetch a file a customer sent (Twilio media URL). Returns (bytes, content type).

    Twilio answers with a redirect to its storage; the redirect is followed once, without our
    credentials, and the download stops at max_bytes."""
    if not is_twilio_media_url(url):
        raise TwilioError("Not a Twilio media URL")
    auth = (settings.twilio_account_sid, settings.twilio_auth_token)
    with httpx.Client(timeout=30, follow_redirects=False) as client:
        response = client.get(url, auth=auth)
        if response.status_code in (301, 302, 303, 307, 308):
            target = response.headers.get("location", "")
            if not target.startswith("https://"):
                raise TwilioError("Twilio media redirect is not HTTPS")
            request = client.build_request("GET", target)
        elif response.status_code == 200:
            return _capped(response.iter_bytes(), max_bytes), response.headers.get("content-type", "")
        else:
            raise TwilioError(f"Twilio media error {response.status_code}")
        with client.send(request, stream=True) as stored:
            if stored.status_code != 200:
                raise TwilioError(f"Twilio media error {stored.status_code}")
            if int(stored.headers.get("content-length") or 0) > max_bytes:
                raise TwilioError("too large")
            return _capped(stored.iter_bytes(), max_bytes), stored.headers.get("content-type", "")


def _capped(chunks, max_bytes: int) -> bytes:
    data = bytearray()
    for chunk in chunks:
        data.extend(chunk)
        if len(data) > max_bytes:
            raise TwilioError("too large")
    return bytes(data)


def send_whatsapp_content(to_phone: str, content_sid: str) -> dict:
    """Send a Content API template (the welcome list-picker). No Body: Twilio renders the content."""
    if not settings.whatsapp_ready:
        raise TwilioError("WhatsApp is not set up (TWILIO_* settings)")
    return _send(_whatsapp_sender(), f"whatsapp:{to_phone}", None, {"ContentSid": content_sid})


def _whatsapp_sender() -> str:
    sender = settings.twilio_whatsapp_from.strip()
    return sender if sender.startswith("whatsapp:") else f"whatsapp:{sender}"  # bare number is fine too


def send_sms(to_phone: str, body: str) -> dict:
    if not settings.sms_ready:
        raise TwilioError("SMS is not set up (SMS_ENABLED and TWILIO_* settings)")
    return _send(settings.twilio_sms_from, to_phone, body[:MAX_SMS])

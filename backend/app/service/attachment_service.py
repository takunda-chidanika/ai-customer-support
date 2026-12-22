"""Store, check, serve and describe attachments.

Files live under MEDIA_DIR: in/{ticket}/{uuid}.{ext} for what customers send, out/{ticket}/...
for what colleagues send. Only out/ files can ever be reached from outside (by Twilio, with a
signed link that expires); in/ files are served only to logged-in staff.
"""

import base64
import hashlib
import hmac
import logging
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.config.settings import settings
from app.repository import attachment_repository, message_repository
from app.util import media_types

logger = logging.getLogger(__name__)
MAX_FILES = 10          # per message
MAX_VISION = 3          # photos described per message
LINK_TTL = 3600         # seconds a Twilio media link works
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{8,300}\.[A-Za-z0-9_-]{20,64}$")


class Refused(Exception):
    """A file we do not accept. The message says why, in words a colleague can read."""


@dataclass
class Prepared:
    """A colleague's file checked and written to out/, waiting for its message row."""
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    storage_path: str


def max_bytes() -> int:
    return settings.media_max_mb * 1024 * 1024


def root() -> Path:
    return Path(settings.media_dir).resolve()


def clean_filename(name: str | None, content_type: str) -> str:
    """For display only: no folders, no control characters, at most 120 characters."""
    name = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()[:120]
    return name or f"file.{media_types.ALLOWED.get(content_type, 'bin')}"


def check(data: bytes, declared: str | None) -> str:
    """The file's real type, or Refused."""
    if not data:
        raise Refused("empty file")
    if len(data) > max_bytes():
        raise Refused(f"larger than {settings.media_max_mb} MB")
    real = media_types.sniff(data)
    if real is None:
        stated = media_types.base_type(declared) or "unknown type"
        raise Refused(f"{stated} is not accepted")
    if not media_types.matches(declared, real):
        raise Refused(f"says {media_types.base_type(declared)} but is {real}")
    return real


def _write(area: str, ticket_id: int, data: bytes, content_type: str) -> str:
    rel = f"{area}/{int(ticket_id)}/{uuid.uuid4().hex}.{media_types.ALLOWED[content_type]}"
    path = root() / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return rel


def path_of(storage_path: str) -> Path:
    """The file on disk; never outside MEDIA_DIR."""
    path = (root() / storage_path).resolve()
    if root() not in path.parents:
        raise Refused("bad path")
    return path


def _note_status(direction: str, content_type: str) -> str | None:
    if direction != "in" or content_type not in media_types.IMAGES:
        return None
    return "pending" if settings.vision_notes and content_type in media_types.VISION else "skipped"


def store(message_id: int, ticket_id: int, data: bytes, declared: str | None, filename: str | None,
          *, source: str, direction: str = "in") -> dict:
    """Check and save one file for a saved message. Raises Refused."""
    real = check(data, declared)
    rel = _write("in" if direction == "in" else "out", ticket_id, data, real)
    return attachment_repository.add(
        message_id, ticket_id, direction, clean_filename(filename, real), real, len(data),
        hashlib.sha256(data).hexdigest(), rel, source, _note_status(direction, real),
    )


def store_incoming(message_id: int, ticket_id: int, files: list[tuple[bytes, str | None, str | None]],
                   source: str, refused: list[str] | None = None, total: int | None = None) -> list[dict]:
    """Save what a customer sent; refused files are noted on the message, never saved.
    `refused` lists reasons for files already turned away (e.g. too big to download); `total`
    is how many files the message had, to note any beyond the limit."""
    saved, refused = [], list(refused or [])
    for data, declared, filename in files[:MAX_FILES]:
        try:
            saved.append(store(message_id, ticket_id, data, declared, filename, source=source))
        except Refused as error:
            refused.append(str(error))
    total = max(total or 0, len(files))
    if total > MAX_FILES:
        refused.append(f"{total - MAX_FILES} more than the {MAX_FILES}-file limit")
    if refused:
        message_repository.append_note(
            message_id, f"[{len(refused)} file{'s' if len(refused) > 1 else ''} not accepted: {'; '.join(refused)[:300]}]")
    return saved


def prepare_outgoing(ticket_id: int, files: list[tuple[bytes, str | None, str | None]]) -> list[Prepared]:
    """Check and write a colleague's files before sending. Raises Refused naming the file."""
    prepared = []
    for data, declared, filename in files:
        try:
            real = check(data, declared)
        except Refused as error:
            raise Refused(f"{clean_filename(filename, '')}: {error}") from error
        prepared.append(Prepared(clean_filename(filename, real), real, len(data),
                                 hashlib.sha256(data).hexdigest(), _write("out", ticket_id, data, real)))
    return prepared


def record_outgoing(message_id: int, ticket_id: int, prepared: list[Prepared]) -> list[dict]:
    return [attachment_repository.add(message_id, ticket_id, "out", p.filename, p.content_type,
                                      p.size_bytes, p.sha256, p.storage_path, "dashboard", None)
            for p in prepared]


def discard(prepared: list[Prepared]) -> None:
    """A send failed: remove the files written for it."""
    for p in prepared:
        try:
            path_of(p.storage_path).unlink(missing_ok=True)
        except (OSError, Refused):
            logger.warning("Could not remove %s", p.storage_path)


# Signed links for Twilio. Only out/ files, only until the expiry.

def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(payload: str) -> str:
    return _b64(hmac.new(settings.jwt_secret.encode(), b"media:" + payload.encode(), hashlib.sha256).digest())


def media_token(storage_path: str, ttl: int = LINK_TTL, now: float | None = None) -> str:
    if not storage_path.startswith("out/"):
        raise Refused("only files a colleague sends can be shared")
    payload = f"{storage_path}|{int((now or time.time()) + ttl)}"
    return f"{_b64(payload.encode())}.{_sign(payload)}"


def verify_token(token: str, now: float | None = None) -> str | None:
    """The out/ path a valid, unexpired token points to, else None."""
    if not TOKEN_RE.match(token or ""):
        return None
    body, signature = token.split(".", 1)
    try:
        payload = _unb64(body).decode()
    except (ValueError, UnicodeDecodeError):
        return None
    if not hmac.compare_digest(_sign(payload), signature):
        return None
    path, _, expires = payload.rpartition("|")
    if not path.startswith("out/") or not expires.isdigit() or int(expires) < (now or time.time()):
        return None
    return path


def public_url(storage_path: str) -> str:
    return f"{settings.public_base_url.rstrip('/')}/api/twilio/media/{media_token(storage_path)}"


# Staff-only notes for photos.

def describe_pending(message_id: int) -> int:
    """Write AI notes for the message's photos. Never raises; returns how many were described."""
    done = 0
    for attachment in attachment_repository.for_message(message_id):
        if attachment["ai_note_status"] != "pending":
            continue
        if done >= MAX_VISION:
            attachment_repository.set_note(attachment["id"], "skipped")
            continue
        try:
            from app.ai.vision_agent import describe

            note = describe(path_of(attachment["storage_path"]).read_bytes(), attachment["content_type"])
            text = note.summary.strip()[:300] + (" (looks damaged)" if note.looks_damaged else "")
            attachment_repository.set_note(attachment["id"], "done", text)
            done += 1
        except Exception:
            logger.exception("Could not describe attachment %s", attachment["id"])
            attachment_repository.set_note(attachment["id"], "failed")
    return done

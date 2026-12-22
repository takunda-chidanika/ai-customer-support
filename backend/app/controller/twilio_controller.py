"""Twilio webhooks: incoming WhatsApp messages and delivery status. Public, no login.

Every request must carry a valid X-Twilio-Signature for the public URL Twilio called; anything
else is refused. Only these two paths are reachable through the tunnel (nginx, port 8081).
"""

import logging

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response, status
from fastapi.responses import FileResponse

from app.client import twilio_client
from app.config.settings import settings
from app.repository import message_repository, sms_repository
from app.service import attachment_service, whatsapp_menu, whatsapp_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/twilio", tags=["twilio"])
EMPTY_TWIML = '<?xml version="1.0" encoding="UTF-8"?><Response></Response>'
MAX_FIELD = 5000


async def _verified_form(request: Request) -> dict[str, str]:
    if not settings.twilio_auth_token or not settings.public_base_url:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Twilio is not set up")
    form = {key: str(value)[:MAX_FIELD] for key, value in (await request.form()).items()}
    url = settings.public_base_url.rstrip("/") + request.url.path
    if not twilio_client.is_valid_signature(url, form, request.headers.get("x-twilio-signature")):
        logger.warning("Refused a Twilio webhook with a bad signature")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bad signature")
    return form


@router.post("/whatsapp")
async def whatsapp(request: Request, background: BackgroundTasks) -> Response:
    form = await _verified_form(request)
    phone = whatsapp_service.phone_from(form.get("From", ""))
    provider_id = form.get("MessageSid") or form.get("SmsMessageSid") or ""
    if not provider_id or not whatsapp_service.is_allowed(phone):
        # Not a tester's number: leave it alone (no ticket, no reply).
        return Response(EMPTY_TWIML, media_type="application/xml")
    try:
        media_count = max(0, min(int(form.get("NumMedia") or 0), 20))
    except ValueError:
        media_count = 0
    # Links to the files; downloaded later in the background job, only from Twilio itself.
    media = [(form[f"MediaUrl{i}"], form.get(f"MediaContentType{i}", ""))
             for i in range(media_count) if form.get(f"MediaUrl{i}")]
    job = whatsapp_service.receive(provider_id, phone, form.get("Body", ""), media_count,
                                   choice=whatsapp_menu.choice_from(form), media=media)
    if job:
        background.add_task(whatsapp_service.answer, job)
    return Response(EMPTY_TWIML, media_type="application/xml")


@router.get("/media/{token}")
def media(token: str) -> FileResponse:
    """A file a colleague sent on WhatsApp, for Twilio to fetch. Public, but only with a signed
    link that expires after an hour, and only for files colleagues sent (never customers')."""
    path = attachment_service.verify_token(token)
    if path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    try:
        file = attachment_service.path_of(path)
    except attachment_service.Refused:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found") from None
    if not file.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    content_type = next((t for t, ext in attachment_service.media_types.ALLOWED.items()
                         if file.suffix == f".{ext}"), "application/octet-stream")
    return FileResponse(file, media_type=content_type,
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@router.post("/status", status_code=status.HTTP_204_NO_CONTENT)
async def delivery_status(request: Request) -> None:
    form = await _verified_form(request)
    sid = form.get("MessageSid") or form.get("SmsSid") or ""
    state = (form.get("MessageStatus") or form.get("SmsStatus") or "").lower()[:20]
    if sid and state:
        if not message_repository.set_delivery_status(sid, state):
            sms_repository.set_status(sid, state)

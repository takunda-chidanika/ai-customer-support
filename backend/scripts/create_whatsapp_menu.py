"""Create the WhatsApp welcome menu as a Twilio list-picker and print its ContentSid.

    uv run python scripts/create_whatsapp_menu.py

Put the printed HX... value in backend/.env as TWILIO_MENU_CONTENT_SID and restart the api.
Run it again after editing resources/whatsapp/menu.json (each run makes a new content item; the
old one can be deleted in the Twilio console under Messaging > Content Template Builder).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402

from app.config.settings import settings  # noqa: E402
from app.service import whatsapp_menu  # noqa: E402

CONTENT_API = "https://content.twilio.com/v1/Content"


def payload(menu: whatsapp_menu.Menu) -> dict:
    return {
        "friendly_name": "musha_living_welcome_menu",
        "language": "en",
        "types": {
            "twilio/list-picker": {
                "body": menu.welcome,
                "button": menu.button,
                "items": [{"id": i.id, "item": i.title, "description": i.description} for i in menu.items],
            },
            "twilio/text": {"body": menu.text()},
        },
    }


def main() -> None:
    if not (settings.twilio_account_sid and settings.twilio_auth_token):
        sys.exit("Set TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN in backend/.env first.")
    response = httpx.post(CONTENT_API, json=payload(whatsapp_menu.load()), timeout=20,
                          auth=(settings.twilio_account_sid, settings.twilio_auth_token))
    data = response.json() if response.content else {}
    if response.status_code >= 400:
        sys.exit(f"Twilio refused it ({response.status_code}): {data.get('message') or response.text[:300]}")
    print(f"Created. Add this to backend/.env:\n\nTWILIO_MENU_CONTENT_SID={data['sid']}\n")
    print("Then: docker compose up -d api")


if __name__ == "__main__":
    main()

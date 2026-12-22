from datetime import UTC, datetime
from typing import Annotated

from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode

# Load .env into the environment, so Pydantic AI also finds OPENAI_API_KEY.
load_dotenv()


class Settings(BaseSettings):
    google_client_id: str
    google_client_secret: str
    google_refresh_token: str
    database_url: str
    classifier_model: str = "openai:gpt-4.1-mini"
    agent_model: str = "openai:gpt-4.1"
    poll_interval_seconds: int = 60
    # Signs dashboard login tokens. Long and random; changing it logs everyone out.
    jwt_secret: str
    jwt_expiry_minutes: int = 480
    # Password for the demo logins created by scripts/seed_demo.py; unset = no demo users.
    demo_password: str | None = None
    company_name: str = "Musha Living"
    # Days and hours on the analytics dashboard are counted in this time zone.
    timezone: str = "Africa/Harare"
    # Emails received before this are never answered. Without it in .env, the
    # cutoff is the time the process started, so old mail is still left alone.
    process_emails_after: datetime = Field(default_factory=lambda: datetime.now(UTC))
    # The test senders: only emails from these addresses (and their Gmail +aliases)
    # are handled. In .env: ALLOWED_SENDERS=a@gmail.com,b@example.com
    allowed_senders: Annotated[list[str], NoDecode] = ["tjchidanika@gmail.com"]

    # Twilio (WhatsApp and SMS). All optional: without them only email is handled.
    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    # Sandbox sender: whatsapp:+14155238886. SMS sender: your Twilio number, e.g. +15551234567.
    twilio_whatsapp_from: str | None = None
    twilio_sms_from: str | None = None
    # The WhatsApp welcome menu as a tap-to-pick list (HX... from scripts/create_whatsapp_menu.py).
    # Empty: the menu goes out as a numbered text list.
    twilio_menu_content_sid: str | None = None
    # The public HTTPS address Twilio calls (the tunnel), e.g. https://support.example.com.
    # Twilio signs requests against it, so it must match what is set in the Twilio console.
    public_base_url: str | None = None
    # While testing, only these numbers are handled (E.164, comma separated). Empty = nobody.
    allowed_phones: Annotated[list[str], NoDecode] = []
    # Text customers when their ticket is closed or expires (one-way, replies are not read).
    sms_enabled: bool = False

    # Email an assigned colleague who is away from the dashboard. Off by default: the demo users'
    # addresses are not real mailboxes. Turn on once agents have real emails on the Users page.
    assignment_emails: bool = False
    # Where the dashboard is, for links in those emails.
    dashboard_url: str = "http://localhost:8080"
    # Attachments (photos, videos, voice notes, PDFs). In Docker MEDIA_DIR is the media volume.
    media_dir: str = "./media"
    media_max_mb: int = 16
    # Staff-only notes describing customer photos. Never sent to customers.
    vision_notes: bool = True
    vision_model: str = "openai:gpt-4.1-mini"

    @property
    def whatsapp_ready(self) -> bool:
        return bool(self.twilio_account_sid and self.twilio_auth_token and self.twilio_whatsapp_from)

    @property
    def sms_ready(self) -> bool:
        return bool(self.sms_enabled and self.twilio_account_sid and self.twilio_auth_token
                    and self.twilio_sms_from)

    @field_validator("allowed_phones", mode="before")
    @classmethod
    def split_phones(cls, value: object) -> object:
        if isinstance(value, str):
            return ["+" + "".join(ch for ch in part if ch.isdigit()) for part in value.split(",")
                    if any(ch.isdigit() for ch in part)]
        return value

    @field_validator("allowed_senders", mode="before")
    @classmethod
    def split_senders(cls, value: object) -> object:
        if isinstance(value, str):
            return [address.strip() for address in value.split(",") if address.strip()]
        return value


settings = Settings()
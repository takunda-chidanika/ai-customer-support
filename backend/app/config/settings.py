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

    @field_validator("allowed_senders", mode="before")
    @classmethod
    def split_senders(cls, value: object) -> object:
        if isinstance(value, str):
            return [address.strip() for address in value.split(",") if address.strip()]
        return value


settings = Settings()
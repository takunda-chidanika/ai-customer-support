"""Request and response shapes for the dashboard API."""

from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

Role = Literal["admin", "agent"]


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: int
    email: EmailStr
    full_name: str
    role: Role
    active: bool
    created_at: datetime
    updated_at: datetime
    last_seen_at: datetime | None = None  # presence, for auto-assignment


class TokenResponse(BaseModel):
    token: str
    user: UserOut


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    role: Role = "agent"
    password: str = Field(min_length=10, max_length=200)


class UserUpdate(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    role: Role
    active: bool
    password: str | None = Field(default=None, min_length=10, max_length=200)


class EntryUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1)


class EntryCreate(BaseModel):
    section: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1)


class TicketReply(BaseModel):
    body: str = Field(min_length=1, max_length=10000)
    close: bool = True


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    messages: list[ChatTurn] = Field(min_length=1, max_length=20)


class BusinessHoursIn(BaseModel):
    weekday: int = Field(ge=1, le=7)
    opens: time
    closes: time


class SlaTargetIn(BaseModel):
    clock: Literal["first_response", "pickup", "close"]
    section: str | None = Field(default=None, max_length=80)
    minutes: int = Field(gt=0, le=60 * 24 * 30)


class SlaRulesIn(BaseModel):
    at_risk_percent: int = Field(ge=10, le=99)
    # Close answered tickets after this many days without a customer reply; 0 = never.
    auto_close_days: int | None = Field(default=None, ge=0, le=90)
    # Escalated tickets: give them to an agent, remind an away agent, then move the ticket on.
    auto_assign: bool | None = None
    remind_after_minutes: int | None = Field(default=None, ge=5, le=240)
    reassign_after_minutes: int | None = Field(default=None, ge=0, le=480)
    business_hours: list[BusinessHoursIn] = Field(max_length=7)
    targets: list[SlaTargetIn] = Field(min_length=3, max_length=100)


class HolidayIn(BaseModel):
    day: date
    name: str = Field(min_length=1, max_length=80)


class AssigneeIn(BaseModel):
    user_id: int | None = None

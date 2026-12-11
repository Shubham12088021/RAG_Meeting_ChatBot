import re
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from .config import MODEL, MODEL_DIR


class Login(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class Register(Login):
    name: str = Field(min_length=1, max_length=100, pattern=r"\S")
    password: str = Field(min_length=10, max_length=256)


class Preferences(BaseModel):
    whisper: Literal["tiny", "base"] = Field(
        default_factory=lambda: (
            "base" if (MODEL_DIR / "base" / "model.bin").is_file() else "tiny"
        )
    )
    model: str = Field(default=MODEL, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,63}$")
    translate: bool = True
    retain_audio: bool = False
    chunk_seconds: int = Field(default=8, ge=4, le=20)


class MeetingInput(BaseModel):
    title: str = Field(min_length=1, max_length=180, pattern=r"\S")
    meeting_date: datetime | None = None
    meeting_url: str = ""
    auto_join: bool = False
    consent: Literal[True]

    @field_validator("meeting_date")
    @classmethod
    def utc(cls, value):
        if value and value.tzinfo:
            return value.astimezone(UTC).replace(tzinfo=None)
        return value

    @field_validator("meeting_url")
    @classmethod
    def validate_url(cls, value):
        value = value.strip().split("?", 1)[0].split("#", 1)[0]
        if value and not re.fullmatch(
            r"https://meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}/?", value
        ):
            raise ValueError(
                "Enter a Google Meet link such as https://meet.google.com/abc-defg-hij"
            )
        return value.rstrip("/")


class MeetingRef(BaseModel):
    meeting_id: str


class AssistantSetup(BaseModel):
    email: EmailStr


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1500, pattern=r"\S")
    meeting_id: str | None = None
    thread_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")

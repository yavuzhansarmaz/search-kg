"""Client request and response schemas matching golden_dataset/schemas.json."""

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _trim(value: Any) -> Any:
    """Trim one string value, passing non-strings through for type validation."""
    return value.strip() if isinstance(value, str) else value


class ClientCreate(BaseModel):
    """Validated client creation payload; the backend generates the id."""

    model_config = ConfigDict(extra="forbid")

    first_name: str
    last_name: str
    email: str
    description: str = ""
    social_links: list[str] = Field(default_factory=list)

    @field_validator("first_name", "last_name", "email", "description", mode="before")
    @classmethod
    def _trim_strings(cls, value: Any) -> Any:
        """Trim every string field before validation."""
        return _trim(value)

    @field_validator("first_name", "last_name", "email")
    @classmethod
    def _required_not_empty(cls, value: str) -> str:
        """Reject required strings that are empty after trimming."""
        if not value:
            raise ValueError("must not be empty")
        return value

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        """Lowercase the email and reject invalid formats."""
        lowered = value.lower()
        if not EMAIL_PATTERN.match(lowered):
            raise ValueError("invalid email format")
        return lowered

    @field_validator("social_links", mode="before")
    @classmethod
    def _normalize_social_links(cls, value: Any) -> Any:
        """Drop blank links and remove duplicates while preserving order."""
        if value is None:
            return []
        if not isinstance(value, list):
            return value
        cleaned: list[str] = []
        for item in value:
            if not isinstance(item, str):
                return value
            trimmed = item.strip()
            if trimmed and trimmed not in cleaned:
                cleaned.append(trimmed)
        return cleaned


class Client(BaseModel):
    """Client response shape; internal indexing fields are never included."""

    id: str
    first_name: str
    last_name: str
    email: str
    description: str = ""
    social_links: list[str] = Field(default_factory=list)


class ClientRead(BaseModel):
    """Client read shape exposing vector_status; embedding is never included."""

    id: str
    first_name: str
    last_name: str
    email: str
    description: str = ""
    social_links: list[str] = Field(default_factory=list)
    vector_status: str

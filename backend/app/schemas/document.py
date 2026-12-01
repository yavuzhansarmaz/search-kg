"""Document request, response, and Gemini extraction schemas."""

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ALLOWED_TYPES = ("utility_bill", "identity_doc", "address_proof", "income_proof", "other")
FIELDS_BY_TYPE: dict[str, tuple[str, ...]] = {
    "utility_bill": ("provider", "account_number", "billing_period", "amount", "address"),
    "identity_doc": ("full_name", "document_number", "date_of_birth", "expiry_date"),
    "address_proof": ("full_name", "address", "issuer", "issue_date"),
    "income_proof": ("full_name", "employer", "income_amount", "period"),
    "other": (),
}
SNAKE_CASE = re.compile(r"^[a-z][a-z0-9_]*$")


def _trim(value: Any) -> Any:
    """Trim one string value, passing non-strings through for type validation."""
    return value.strip() if isinstance(value, str) else value


class DocumentCreate(BaseModel):
    """Validated document creation payload; content is rejected over 8000 characters."""

    model_config = ConfigDict(extra="forbid")

    title: str
    content: str = Field(max_length=8000)

    @field_validator("title", "content", mode="before")
    @classmethod
    def _trim_strings(cls, value: Any) -> Any:
        """Trim title and content before length and emptiness checks."""
        return _trim(value)

    @field_validator("title", "content")
    @classmethod
    def _required_not_empty(cls, value: str) -> str:
        """Reject required strings that are empty after trimming."""
        if not value:
            raise ValueError("must not be empty")
        return value


class Document(BaseModel):
    """Document response shape; sha256 and embedding are never included."""

    id: str
    client_id: str
    title: str
    content: str
    type: str
    extracted_fields: dict[str, str] = Field(default_factory=dict)
    summary: str
    created_at: str
    duplicate: bool = False


class DocumentRead(BaseModel):
    """Document list shape without content or sha256, exposing vector_status."""

    id: str
    client_id: str
    title: str
    type: str
    summary: str
    extracted_fields: dict[str, str] = Field(default_factory=dict)
    created_at: str
    vector_status: str


class GeminiExtraction(BaseModel):
    """Server-validated Gemini extraction and summary output."""

    model_config = ConfigDict(extra="forbid")

    type: str
    extracted_fields: dict[str, Any] = Field(default_factory=dict)
    summary: str

    @field_validator("type", mode="before")
    @classmethod
    def _trim_type(cls, value: Any) -> Any:
        """Trim the type value before the enum check."""
        return _trim(value)

    @field_validator("summary", mode="before")
    @classmethod
    def _trim_summary(cls, value: Any) -> Any:
        """Trim the summary before the emptiness and length checks."""
        return _trim(value)

    @model_validator(mode="after")
    def _validate_extraction(self) -> "GeminiExtraction":
        """Validate type, field keys and values, and summary per PLAN section 5.4."""
        if self.type not in ALLOWED_TYPES:
            raise ValueError(f"type must be one of {', '.join(ALLOWED_TYPES)}")
        if not isinstance(self.summary, str) or not self.summary.strip():
            raise ValueError("summary must be a non-empty string")
        if len(self.summary.strip()) > 1000:
            raise ValueError("summary must be at most 1000 characters")
        self.summary = self.summary.strip()
        if not isinstance(self.extracted_fields, dict):
            raise ValueError("extracted_fields must be an object")
        if self.type == "other":
            if len(self.extracted_fields) > 20:
                raise ValueError("extracted_fields for other must have at most 20 entries")
            for key in self.extracted_fields:
                if not isinstance(key, str) or not SNAKE_CASE.match(key):
                    raise ValueError(f"extracted_fields key {key!r} must be snake_case")
        else:
            allowed = set(FIELDS_BY_TYPE[self.type])
            for key in self.extracted_fields:
                if key not in allowed:
                    raise ValueError(f"extracted_fields key {key!r} is not allowed for {self.type}")
        cleaned: dict[str, str] = {}
        for key, value in self.extracted_fields.items():
            if not isinstance(value, str):
                raise ValueError(f"extracted_fields.{key} must be a string")
            trimmed = value.strip()
            if not trimmed:
                raise ValueError(f"extracted_fields.{key} must not be empty")
            if len(trimmed) > 200:
                raise ValueError(f"extracted_fields.{key} must be at most 200 characters")
            cleaned[key] = trimmed
        self.extracted_fields = cleaned
        return self

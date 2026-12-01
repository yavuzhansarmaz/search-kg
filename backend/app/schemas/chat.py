"""Chat request and response schemas matching golden_dataset/schemas.json."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.search import SearchResult


class ChatRequest(BaseModel):
    """Validated chat question; the question must be non-empty after trimming."""

    model_config = ConfigDict(extra="forbid")

    question: str

    @field_validator("question", mode="before")
    @classmethod
    def _trim_question(cls, value: Any) -> Any:
        """Trim the question before validation."""
        return value.strip() if isinstance(value, str) else value

    @field_validator("question")
    @classmethod
    def _question_not_empty(cls, value: str) -> str:
        """Reject a question that is empty after trimming."""
        if not value:
            raise ValueError("must not be empty")
        return value


class ChatResponse(BaseModel):
    """Chat answer plus the search results used as its sources."""

    answer: str
    sources: list[SearchResult] = Field(default_factory=list)

"""Search result schema matching PLAN.md section 6."""

from typing import Literal

from pydantic import BaseModel


class SearchResult(BaseModel):
    """One mixed search result; kind-specific fields come only from Neo4j."""

    kind: Literal["client", "document"]
    id: str
    score: float
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    description: str | None = None
    social_links: list[str] | None = None
    client_id: str | None = None
    client_name: str | None = None
    title: str | None = None
    type: str | None = None
    summary: str | None = None
    created_at: str | None = None

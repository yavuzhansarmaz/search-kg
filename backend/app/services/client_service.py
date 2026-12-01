"""Client creation, duplicate handling, and PENDING resume logic."""

import re
import uuid
from collections.abc import Callable
from typing import Any

from app.repositories import client_repo
from app.schemas.client import ClientCreate
from app.services.indexing_service import ConstraintViolationError, ServiceUnavailableError, embed_text, index_client

DATABASE_UNAVAILABLE_DETAIL = "database unavailable"


class DuplicateClientError(Exception):
    """An ACTIVE client already owns the requested email."""

    def __init__(self, existing_id: str) -> None:
        """Store the existing client id named in the 409 response."""
        super().__init__(existing_id)
        self.existing_id = existing_id


def build_embedding_text(first_name: str, last_name: str, email: str, description: str) -> str:
    """Build the exact client embedding text with email-parts enrichment."""
    email_parts = " ".join(part for part in re.split(r"[^0-9A-Za-z]+", email) if part)
    return first_name + " " + last_name + " " + email + " " + email_parts + " " + description


def _response(node: dict) -> dict:
    """Project a stored client node to the public Client shape."""
    return {"id": node["id"], "first_name": node["first_name"], "last_name": node["last_name"], "email": node["email"], "description": node.get("description", ""), "social_links": list(node.get("social_links") or [])}


def _get_by_email(driver: Any, email: str) -> dict | None:
    """Fetch a client by email, mapping Neo4j failures to database 503."""
    try:
        return client_repo.get_client_by_email(driver, email)
    except Exception as exc:
        raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL) from exc


def _resume_client(driver: Any, vector_store: Any, existing: dict, *, vector_store_available: bool) -> dict:
    """Complete a PENDING client from its stored fields without a new node."""
    text = build_embedding_text(existing["first_name"], existing["last_name"], existing["email"], existing.get("description", ""))
    vector = embed_text(vector_store, text, vector_store_available=vector_store_available)
    return _response(index_client(driver, vector_store, client=dict(existing), vector=vector, create_pending=False, vector_store_available=vector_store_available))


def _handle_existing(driver: Any, vector_store: Any, existing: dict, *, vector_store_available: bool) -> dict:
    """Return 409 for ACTIVE duplicates or resume PENDING duplicates."""
    if existing.get("vector_status") == "ACTIVE":
        raise DuplicateClientError(str(existing["id"]))
    return _resume_client(driver, vector_store, existing, vector_store_available=vector_store_available)


def create_client(driver: Any, vector_store: Any, payload: ClientCreate, *, vector_store_available: bool = True, id_factory: Callable[[], Any] = uuid.uuid4) -> dict:
    """Create a client through embed, PENDING, upsert, and ACTIVE, or resume a PENDING duplicate."""
    existing = _get_by_email(driver, payload.email)
    if existing is not None:
        return _handle_existing(driver, vector_store, existing, vector_store_available=vector_store_available)
    fields = {"id": str(id_factory()), "first_name": payload.first_name, "last_name": payload.last_name, "email": payload.email, "description": payload.description, "social_links": list(payload.social_links)}
    vector = embed_text(vector_store, build_embedding_text(fields["first_name"], fields["last_name"], fields["email"], fields["description"]), vector_store_available=vector_store_available)
    try:
        active = index_client(driver, vector_store, client=fields, vector=vector, create_pending=True, vector_store_available=vector_store_available)
    except ConstraintViolationError:
        raced = _get_by_email(driver, payload.email)
        if raced is None:
            raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL) from None
        return _handle_existing(driver, vector_store, raced, vector_store_available=vector_store_available)
    return _response(active)

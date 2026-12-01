"""Shared PENDING to ACTIVE cross-store indexing sequence."""

from typing import Any

from neo4j.exceptions import ConstraintError

from app.clients.pinecone_client import EXPECTED_DIMENSION, UNAVAILABLE_DETAIL
from app.repositories import client_repo

EMBEDDING_UNAVAILABLE_DETAIL = "embedding service unavailable"
DATABASE_UNAVAILABLE_DETAIL = "database unavailable"


class ServiceUnavailableError(Exception):
    """A required external service could not complete the request."""

    def __init__(self, detail: str) -> None:
        """Store the 503 detail naming the unavailable service."""
        super().__init__(detail)
        self.detail = detail


class ConstraintViolationError(Exception):
    """A Neo4j uniqueness constraint rejected a create."""


def ensure_vector_store_available(vector_store_available: bool) -> None:
    """Raise 503 vector store unavailable when the startup index check failed."""
    if not vector_store_available:
        raise ServiceUnavailableError(UNAVAILABLE_DETAIL)


def embed_text(vector_store: Any, text: str, *, vector_store_available: bool = True) -> list[float]:
    """Embed text through the vector store, mapping failures to embedding 503."""
    ensure_vector_store_available(vector_store_available)
    try:
        vector = vector_store.embed(text)
    except Exception as exc:
        raise ServiceUnavailableError(EMBEDDING_UNAVAILABLE_DETAIL) from exc
    if not vector or len(vector) != EXPECTED_DIMENSION:
        raise ServiceUnavailableError(EMBEDDING_UNAVAILABLE_DETAIL)
    return [float(value) for value in vector]


def upsert_vector(vector_store: Any, vector_id: str, vector: list[float], metadata: dict, *, vector_store_available: bool = True) -> None:
    """Upsert one vector, mapping failures to vector store 503."""
    ensure_vector_store_available(vector_store_available)
    try:
        vector_store.upsert(vector_id, vector, metadata)
    except Exception as exc:
        raise ServiceUnavailableError(UNAVAILABLE_DETAIL) from exc


def index_client(driver: Any, vector_store: Any, *, client: dict, vector: list[float], create_pending: bool, vector_store_available: bool = True) -> dict:
    """Run PENDING creation when needed, Pinecone upsert, then the ACTIVE flip for one client."""
    ensure_vector_store_available(vector_store_available)
    stored = dict(client)
    if create_pending:
        try:
            created = client_repo.create_client(driver, client_id=stored["id"], first_name=stored["first_name"], last_name=stored["last_name"], email=stored["email"], description=stored.get("description", ""), social_links=list(stored.get("social_links") or []), vector_status="PENDING")
        except ConstraintError as exc:
            raise ConstraintViolationError(str(exc)) from exc
        except Exception as exc:
            raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL) from exc
        if created is None:
            raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL)
        stored = dict(created)
    metadata = {"kind": "client", "client_id": stored["id"], "email": stored["email"]}
    upsert_vector(vector_store, stored["id"], vector, metadata, vector_store_available=vector_store_available)
    try:
        active = client_repo.mark_client_active(driver, stored["id"])
    except Exception as exc:
        raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL) from exc
    if active is None:
        raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL)
    return dict(active)

"""Shared PENDING to ACTIVE cross-store indexing sequence."""

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from neo4j.exceptions import ConstraintError

from app.clients.pinecone_client import EXPECTED_DIMENSION, UNAVAILABLE_DETAIL
from app.repositories import client_repo, document_repo, heartbeat_repo
from app.services.embedding_text import build_client_embedding_text, build_client_metadata, build_document_embedding_text, build_document_metadata, build_owner_embedding_text, parse_extracted_fields

logger = logging.getLogger(__name__)

RECONCILE_INTERVAL_SECONDS = 600
HEARTBEAT_MAX_AGE = timedelta(hours=24)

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


def embed_text(vector_store: Any, text: str, *, vector_store_available: bool = True, input_type: str = "passage") -> list[float]:
    """Embed text through the vector store, mapping failures to embedding 503.

    input_type is "passage" for stored client/document texts and "query"
    for search/chat questions (asymmetric embedding model; see
    PineconeClient.embed).
    """
    ensure_vector_store_available(vector_store_available)
    try:
        vector = vector_store.embed(text, input_type=input_type)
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


def query_vectors(vector_store: Any, vector: list[float], top_k: int, filter: dict | None = None, *, vector_store_available: bool = True) -> list[dict]:
    """Query vectors, mapping failures to vector store 503."""
    ensure_vector_store_available(vector_store_available)
    try:
        return list(vector_store.query(vector, top_k, filter))
    except Exception as exc:
        raise ServiceUnavailableError(UNAVAILABLE_DETAIL) from exc


def upsert_vector_with_retry(vector_store: Any, vector_id: str, vector: list[float], metadata: dict, *, vector_store_available: bool = True, attempts: int = 3, sleeper: Callable[[float], None] = time.sleep) -> None:
    """Upsert one vector with up to three attempts and exponential backoff."""
    ensure_vector_store_available(vector_store_available)
    for attempt in range(attempts):
        try:
            vector_store.upsert(vector_id, vector, metadata)
            return
        except Exception as exc:
            if attempt == attempts - 1:
                raise ServiceUnavailableError(UNAVAILABLE_DETAIL) from exc
            sleeper(0.1 * (2**attempt))


def index_document(driver: Any, vector_store: Any, *, document: dict, vector: list[float], metadata: dict, create_pending: bool, vector_store_available: bool = True, sleeper: Callable[[float], None] = time.sleep) -> dict:
    """Run PENDING creation when needed, retried Pinecone upsert, then the ACTIVE flip for one document."""
    ensure_vector_store_available(vector_store_available)
    stored = dict(document)
    if create_pending:
        try:
            created = document_repo.create_document(driver, document_id=stored["id"], client_id=stored["client_id"], title=stored["title"], content=stored["content"], sha256=stored["sha256"], doc_type=stored["type"], extracted_fields_json=stored["extracted_fields_json"], summary=stored["summary"], created_at=stored["created_at"], vector_status="PENDING")
        except Exception as exc:
            raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL) from exc
        if created is None:
            raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL)
        stored = dict(created)
    upsert_vector_with_retry(vector_store, stored["id"], vector, metadata, vector_store_available=vector_store_available, sleeper=sleeper)
    try:
        active = document_repo.mark_document_active(driver, stored["id"])
    except Exception as exc:
        raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL) from exc
    if active is None:
        raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL)
    return dict(active)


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
    metadata = build_client_metadata(stored)
    upsert_vector(vector_store, stored["id"], vector, metadata, vector_store_available=vector_store_available)
    try:
        active = client_repo.mark_client_active(driver, stored["id"])
    except Exception as exc:
        raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL) from exc
    if active is None:
        raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL)
    return dict(active)


def _as_utc_datetime(value: Any) -> datetime | None:
    """Normalize a stored heartbeat timestamp to an aware UTC datetime."""
    if value is None:
        return None
    if hasattr(value, "to_native"):
        value = value.to_native()
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def maybe_write_heartbeat(driver: Any, *, now: datetime | None = None, now_factory: Callable[[], datetime] | None = None) -> bool:
    """Write the Aura heartbeat only when the last write is older than 24 hours."""
    current = _as_utc_datetime(now or (now_factory or (lambda: datetime.now(timezone.utc)))())
    last_seen = _as_utc_datetime(heartbeat_repo.get_heartbeat_last_seen(driver))
    if last_seen is not None and current is not None and current - last_seen <= HEARTBEAT_MAX_AGE:
        return False
    heartbeat_repo.write_heartbeat(driver)
    return True


def reconcile_pending(driver: Any, vector_store: Any, *, vector_store_available: bool = True, sleeper: Callable[[float], None] = lambda _seconds: None) -> dict:
    """Complete every PENDING client and document in place under its existing UUID."""
    completed = {"clients": 0, "documents": 0}
    try:
        pending_clients = client_repo.list_pending_clients(driver)
    except Exception:
        logger.exception("Reconciler could not scan PENDING clients")
        pending_clients = []
    for node in pending_clients:
        try:
            text = build_client_embedding_text(node["first_name"], node["last_name"], node["email"], node.get("description", ""))
            vector = embed_text(vector_store, text, vector_store_available=vector_store_available)
            index_client(driver, vector_store, client=dict(node), vector=vector, create_pending=False, vector_store_available=vector_store_available)
            completed["clients"] += 1
        except Exception:
            logger.exception("Reconciler left client %s PENDING", node.get("id"))
    try:
        pending_documents = document_repo.list_pending_documents(driver)
    except Exception:
        logger.exception("Reconciler could not scan PENDING documents")
        pending_documents = []
    for node in pending_documents:
        try:
            extracted = parse_extracted_fields(node)
            doc_type = str(node["type"])
            text = build_document_embedding_text(node["title"], node["content"], node["summary"], doc_type, extracted, owner_text=_owner_text(driver, str(node["client_id"])))
            vector = embed_text(vector_store, text, vector_store_available=vector_store_available)
            metadata = build_document_metadata(str(node["client_id"]), doc_type, extracted)
            index_document(driver, vector_store, document=dict(node), vector=vector, metadata=metadata, create_pending=False, vector_store_available=vector_store_available, sleeper=sleeper)
            completed["documents"] += 1
        except Exception:
            logger.exception("Reconciler left document %s PENDING", node.get("id"))
    return completed


def _owner_text(driver: Any, client_id: str) -> str:
    """Build the owner segment for one document from its client node, if found."""
    owner = client_repo.get_client_by_id(driver, client_id)
    if owner is None:
        return ""
    return build_owner_embedding_text(owner["first_name"], owner["last_name"], owner["email"])


def reembed_documents(driver: Any, vector_store: Any, *, vector_store_available: bool = True, sleeper: Callable[[float], None] = lambda _seconds: None) -> dict:
    """Re-embed every stored document under its existing UUID (one-time backfill).

    Used when the document embedding text changes (e.g. the owner segment
    was added): stored fields are rebuilt into the current text, re-embedded,
    and upserted under the same id, so no duplicate nodes or vectors arise
    and reruns are safe.
    """
    completed = {"documents": 0}
    try:
        documents = document_repo.list_all_documents(driver)
    except Exception:
        logger.exception("Re-embed could not scan documents")
        return completed
    for node in documents:
        try:
            extracted = parse_extracted_fields(node)
            doc_type = str(node["type"])
            text = build_document_embedding_text(node["title"], node["content"], node["summary"], doc_type, extracted, owner_text=_owner_text(driver, str(node["client_id"])))
            vector = embed_text(vector_store, text, vector_store_available=vector_store_available)
            metadata = build_document_metadata(str(node["client_id"]), doc_type, extracted)
            index_document(driver, vector_store, document=dict(node), vector=vector, metadata=metadata, create_pending=False, vector_store_available=vector_store_available, sleeper=sleeper)
            completed["documents"] += 1
        except Exception:
            logger.exception("Re-embed left document %s unchanged", node.get("id"))
    return completed


def run_reconciliation_cycle(driver: Any, vector_store: Any, *, vector_store_available: bool = True, now: datetime | None = None, now_factory: Callable[[], datetime] | None = None) -> dict:
    """Run one reconciler pass plus the 24-hour heartbeat check for this tick."""
    completed = reconcile_pending(driver, vector_store, vector_store_available=vector_store_available)
    heartbeat_written = False
    try:
        heartbeat_written = maybe_write_heartbeat(driver, now=now, now_factory=now_factory)
    except Exception:
        logger.exception("Heartbeat write failed; it will be retried on the next run")
    return {**completed, "heartbeat_written": heartbeat_written}


async def run_background_loop(driver: Any, vector_store: Any, *, vector_store_available: bool = True, interval_seconds: float = RECONCILE_INTERVAL_SECONDS, now_factory: Callable[[], datetime] | None = None, sleep: Callable[[float], Any] | None = None) -> None:
    """Run reconciliation at startup, then every interval until cancelled."""
    sleeper = sleep or asyncio.sleep
    while True:
        try:
            run_reconciliation_cycle(driver, vector_store, vector_store_available=vector_store_available, now_factory=now_factory)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Background reconciliation cycle failed")
        await sleeper(interval_seconds)

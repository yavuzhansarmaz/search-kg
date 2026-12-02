"""Document pipeline: SHA dedup, vector dedup, Gemini, validation, selective embedding, persistence."""

import hashlib
import json
import re
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from app.clients.gemini_client import INVALID_DETAIL, UNAVAILABLE_DETAIL as LLM_UNAVAILABLE_DETAIL
from app.repositories import client_repo, document_repo
from app.schemas.document import FIELDS_BY_TYPE, DocumentCreate, GeminiExtraction
from app.services.embedding_text import SELECTED_FIELDS, TECHNICAL_KEY_PARTS, build_document_embedding_text as build_embedding_text, build_document_metadata as build_pinecone_metadata, build_owner_embedding_text, parse_extracted_fields as _parse_extracted_fields, select_extracted_fields
from app.services.indexing_service import ServiceUnavailableError, embed_text, index_document, query_vectors

DATABASE_UNAVAILABLE_DETAIL = "database unavailable"
DEDUP_THRESHOLD = 0.95


class DocumentNotFoundError(Exception):
    """The target client does not exist."""


def normalize_content_for_sha(content: str) -> str:
    """Normalize content for SHA: lowercase, strip, and collapse whitespace."""
    return re.sub(r"\s+", " ", content.strip().lower())


def compute_sha256(content: str) -> str:
    """Compute the SHA-256 hex digest of the normalized content."""
    return hashlib.sha256(normalize_content_for_sha(content).encode("utf-8")).hexdigest()


def _created_at_text(value: Any) -> str:
    """Render a stored created_at value as an ISO-8601 string."""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def document_response(node: dict, *, duplicate: bool) -> dict:
    """Project a stored document node to the public Document shape."""
    return {"id": str(node["id"]), "client_id": str(node["client_id"]), "title": node["title"], "content": node["content"], "type": node["type"], "extracted_fields": _parse_extracted_fields(node), "summary": node["summary"], "created_at": _created_at_text(node["created_at"]), "duplicate": duplicate}


def _db(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Run one repository call, mapping Neo4j failures to database 503."""
    try:
        return func(*args, **kwargs)
    except ServiceUnavailableError:
        raise
    except Exception as exc:
        raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL) from exc


def _validate_extraction(raw: Any) -> GeminiExtraction:
    """Parse raw Gemini output into a validated GeminiExtraction."""
    data = raw
    if isinstance(raw, str):
        data = json.loads(raw)
    if hasattr(data, "model_dump"):
        data = data.model_dump()
    if not isinstance(data, dict):
        raise ValueError("llm output must be a JSON object")
    return GeminiExtraction.model_validate(data)


def _extraction_errors(exc: Exception) -> list[str]:
    """Render validation failures for the corrective retry prompt."""
    if isinstance(exc, ValidationError):
        return [f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()]
    return [str(exc)]


def _extract_with_retry(llm: Any, title: str, content: str) -> GeminiExtraction:
    """Run one Gemini call plus at most one corrective retry, else raise invalid-response 503."""
    errors: list[str] | None = None
    for _attempt in range(2):
        try:
            raw = llm.extract_document(title, content, errors)
        except Exception as exc:
            raise ServiceUnavailableError(LLM_UNAVAILABLE_DETAIL) from exc
        try:
            return _validate_extraction(raw)
        except Exception as exc:
            errors = _extraction_errors(exc)
    raise ServiceUnavailableError(INVALID_DETAIL)


def _owner_text(driver: Any, client_id: str) -> str:
    """Build the owner segment for one document from its client node, if found."""
    owner = _db(client_repo.get_client_by_id, driver, client_id)
    if owner is None:
        return ""
    return build_owner_embedding_text(owner["first_name"], owner["last_name"], owner["email"])


def _resume_pending(driver: Any, vector_store: Any, node: dict, *, vector_store_available: bool) -> dict:
    """Complete a PENDING document from stored fields and return it with duplicate false."""
    extracted = _parse_extracted_fields(node)
    doc_type = str(node["type"])
    text = build_embedding_text(node["title"], node["content"], node["summary"], doc_type, extracted, owner_text=_owner_text(driver, str(node["client_id"])))
    vector = embed_text(vector_store, text, vector_store_available=vector_store_available)
    metadata = build_pinecone_metadata(str(node["client_id"]), doc_type, extracted)
    active = index_document(driver, vector_store, document=dict(node), vector=vector, metadata=metadata, create_pending=False, vector_store_available=vector_store_available)
    return document_response(active, duplicate=False)


def _vector_dedup_hit(driver: Any, vector_store: Any, client_id: str, content: str, *, vector_store_available: bool) -> dict | None:
    """Return the nearest ACTIVE document node above the dedup threshold, if any."""
    provisional = embed_text(vector_store, content, vector_store_available=vector_store_available)
    matches = query_vectors(vector_store, provisional, 10, {"kind": "document", "client_id": client_id}, vector_store_available=vector_store_available)
    for match in matches:
        match_id = match.get("id") if isinstance(match, dict) else None
        if not match_id:
            continue
        node = _db(document_repo.get_document_by_id, driver, str(match_id))
        if node is None or node.get("vector_status") != "ACTIVE":
            continue
        score = match.get("score")
        if score is not None and float(score) > DEDUP_THRESHOLD:
            return node
        return None
    return None


def create_document(driver: Any, vector_store: Any, llm: Any, client_id: str, payload: DocumentCreate, *, vector_store_available: bool = True, id_factory: Callable[[], Any] = uuid.uuid4, now_factory: Callable[[], datetime] | None = None) -> tuple[dict, int]:
    """Create one document through the ordered pipeline, returning the body and status code."""
    client = _db(client_repo.get_client_by_id, driver, client_id)
    if client is None:
        raise DocumentNotFoundError(client_id)
    title, content = payload.title, payload.content
    sha256 = compute_sha256(content)
    existing = _db(document_repo.get_document_by_sha256, driver, client_id, sha256)
    if existing is not None:
        if existing.get("vector_status") == "ACTIVE":
            return document_response(existing, duplicate=True), 200
        return _resume_pending(driver, vector_store, existing, vector_store_available=vector_store_available), 201
    hit = _vector_dedup_hit(driver, vector_store, client_id, content, vector_store_available=vector_store_available)
    if hit is not None:
        return document_response(hit, duplicate=True), 200
    extraction = _extract_with_retry(llm, title, content)
    extracted = dict(extraction.extracted_fields)
    owner_text = build_owner_embedding_text(client["first_name"], client["last_name"], client["email"])
    text = build_embedding_text(title, content, extraction.summary, extraction.type, extracted, owner_text=owner_text)
    vector = embed_text(vector_store, text, vector_store_available=vector_store_available)
    now = (now_factory or (lambda: datetime.now(timezone.utc)))()
    created_at = now.isoformat().replace("+00:00", "Z") if hasattr(now, "isoformat") else str(now)
    document = {"id": str(id_factory()), "client_id": client_id, "title": title, "content": content, "sha256": sha256, "type": extraction.type, "extracted_fields_json": json.dumps(extracted), "summary": extraction.summary, "created_at": created_at}
    metadata = build_pinecone_metadata(client_id, extraction.type, extracted)
    active = index_document(driver, vector_store, document=document, vector=vector, metadata=metadata, create_pending=True, vector_store_available=vector_store_available)
    return document_response(active, duplicate=False), 201

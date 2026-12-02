"""Shared semantic search pipeline: embed, one query, Neo4j hydration, truncate."""

from typing import Any, Callable

from app.repositories import client_repo, document_repo
from app.services.indexing_service import ServiceUnavailableError, embed_text, query_vectors

DATABASE_UNAVAILABLE_DETAIL = "database unavailable"
QUERY_TOP_K = 20
RESULT_LIMIT = 10


def _db(func: Callable[..., Any], *args: Any) -> Any:
    """Run one repository call, mapping Neo4j failures to database 503."""
    try:
        return func(*args)
    except ServiceUnavailableError:
        raise
    except Exception as exc:
        raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL) from exc


def _created_at_text(value: Any) -> str:
    """Render a stored created_at value as an ISO-8601 string."""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _client_result(node: dict, score: float) -> dict:
    """Project an ACTIVE client node to the search result shape."""
    return {"kind": "client", "id": str(node["id"]), "score": score, "first_name": node["first_name"], "last_name": node["last_name"], "email": node["email"], "description": node.get("description", ""), "social_links": list(node.get("social_links") or [])}


def _document_result(node: dict, score: float) -> dict:
    """Project an ACTIVE document node to the search result shape."""
    return {"kind": "document", "id": str(node["id"]), "score": score, "client_id": str(node["client_id"]), "title": node["title"], "type": node["type"], "summary": node["summary"], "created_at": _created_at_text(node["created_at"])}


def _hydrate_one(driver: Any, match_id: str, score: float) -> dict | None:
    """Hydrate one Pinecone hit from Neo4j, keeping only ACTIVE records."""
    client = _db(client_repo.get_client_by_id, driver, match_id)
    if client is not None:
        return _client_result(client, score) if client.get("vector_status") == "ACTIVE" else None
    document = _db(document_repo.get_document_by_id, driver, match_id)
    if document is not None:
        return _document_result(document, score) if document.get("vector_status") == "ACTIVE" else None
    return None


def search(driver: Any, vector_store: Any, query: str, *, vector_store_available: bool = True) -> list[dict]:
    """Return at most 10 ACTIVE results in Pinecone score order for one query."""
    vector = embed_text(vector_store, query.strip(), vector_store_available=vector_store_available, input_type="query")
    matches = query_vectors(vector_store, vector, QUERY_TOP_K, None, vector_store_available=vector_store_available)
    results: list[dict] = []
    for match in matches:
        if not isinstance(match, dict) or not match.get("id"):
            continue
        result = _hydrate_one(driver, str(match["id"]), float(match.get("score") or 0.0))
        if result is not None:
            results.append(result)
        if len(results) >= RESULT_LIMIT:
            break
    return results

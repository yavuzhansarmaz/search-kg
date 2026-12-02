"""Shared semantic search pipeline: embed, one query, Neo4j hydration, truncate."""

from typing import Any, Callable

from app.repositories import client_repo, document_repo
from app.services.indexing_service import ServiceUnavailableError, embed_text, query_vectors

DATABASE_UNAVAILABLE_DETAIL = "database unavailable"
QUERY_TOP_K = 20
RESULT_LIMIT = 10
# Graph rerank: a document whose owner client also matches the query gets
# its cosine multiplied by (1 + OWNER_BONUS_WEIGHT * owner_cosine). Pure
# cosine cannot do this: a short client record (name+email+description)
# out-scores a long document on identity-heavy queries ("John Doe address
# proof Nevis Wealth": client 0.53 vs his utility bill 0.43), so the
# (Client)-[:HAS_DOCUMENT]->(Document) edge is used for ranking. The
# multiplier is bounded by the document's own cosine — a weakly matching
# document of a strongly matching client is barely lifted, so a pure
# identity query ("Nevis Wealth") still returns the client first.
OWNER_BONUS_WEIGHT = 0.5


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


def _document_result(node: dict, score: float, *, client_name: str) -> dict:
    """Project an ACTIVE document node to the search result shape."""
    return {"kind": "document", "id": str(node["id"]), "score": score, "client_id": str(node["client_id"]), "client_name": client_name, "title": node["title"], "type": node["type"], "summary": node["summary"], "created_at": _created_at_text(node["created_at"])}


def _owner_name(driver: Any, client_id: str) -> str:
    """Resolve the owning client's display name, or empty if the client is missing."""
    owner = _db(client_repo.get_client_by_id, driver, client_id)
    if owner is None:
        return ""
    return f"{owner.get('first_name', '')} {owner.get('last_name', '')}".strip()


def _hydrate_one(driver: Any, match_id: str, score: float) -> dict | None:
    """Hydrate one Pinecone hit from Neo4j, keeping only ACTIVE records."""
    client = _db(client_repo.get_client_by_id, driver, match_id)
    if client is not None:
        return _client_result(client, score) if client.get("vector_status") == "ACTIVE" else None
    document = _db(document_repo.get_document_by_id, driver, match_id)
    if document is not None:
        if document.get("vector_status") != "ACTIVE":
            return None
        return _document_result(document, score, client_name=_owner_name(driver, str(document["client_id"])))
    return None


def search(driver: Any, vector_store: Any, query: str, *, vector_store_available: bool = True) -> list[dict]:
    """Return at most 10 ACTIVE results ranked by score for one query.

    The returned score is the ranking score: the Pinecone cosine, except
    documents whose owner client is among the same matches are multiplied
    by (1 + OWNER_BONUS_WEIGHT * owner_cosine) before ranking.
    """
    vector = embed_text(vector_store, query.strip(), vector_store_available=vector_store_available, input_type="query")
    matches = query_vectors(vector_store, vector, QUERY_TOP_K, None, vector_store_available=vector_store_available)
    match_scores = {str(match["id"]): float(match.get("score") or 0.0) for match in matches if isinstance(match, dict) and match.get("id")}
    results: list[dict] = []
    for match in matches:
        if not isinstance(match, dict) or not match.get("id"):
            continue
        result = _hydrate_one(driver, str(match["id"]), float(match.get("score") or 0.0))
        if result is None:
            continue
        if result["kind"] == "document":
            owner_score = match_scores.get(str(result["client_id"]))
            if owner_score is not None:
                result["score"] = result["score"] * (1 + OWNER_BONUS_WEIGHT * owner_score)
        results.append(result)
    results.sort(key=lambda item: item["score"], reverse=True)
    return results[:RESULT_LIMIT]

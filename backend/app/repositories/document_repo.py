"""Document Cypher only; all statements are parameterised."""

from typing import Any

from app.repositories.driver import execute, execute_single

VALID_STATUSES = ("PENDING", "ACTIVE")


def _node(row: dict | None, key: str) -> dict | None:
    """Return a node dict from a query row, if present."""
    if row is None:
        return None
    value = row.get(key)
    return dict(value) if value is not None else None


def create_document(driver: Any, *, document_id: str, client_id: str, title: str, content: str, sha256: str, doc_type: str, extracted_fields_json: str, summary: str, created_at: Any, vector_status: str = "PENDING") -> dict | None:
    """Create one Document linked to its Client via HAS_DOCUMENT."""
    row = execute_single(driver, "MATCH (c:Client {id: $client_id}) CREATE (d:Document {id: $id, client_id: $client_id, title: $title, content: $content, sha256: $sha256, type: $type, extracted_fields_json: $extracted_fields_json, summary: $summary, vector_status: $vector_status, created_at: $created_at}) CREATE (c)-[:HAS_DOCUMENT]->(d) RETURN d", {"id": document_id, "client_id": client_id, "title": title, "content": content, "sha256": sha256, "type": doc_type, "extracted_fields_json": extracted_fields_json, "summary": summary, "vector_status": vector_status, "created_at": created_at})
    return _node(row, "d")


def get_document_by_id(driver: Any, document_id: str) -> dict | None:
    """Return one Document by id, or None."""
    return _node(execute_single(driver, "MATCH (d:Document {id: $id}) RETURN d", {"id": document_id}), "d")


def get_document_by_sha256(driver: Any, client_id: str, sha256: str) -> dict | None:
    """Return one Document by SHA-256 within one client, or None."""
    return _node(execute_single(driver, "MATCH (d:Document {client_id: $client_id, sha256: $sha256}) RETURN d", {"client_id": client_id, "sha256": sha256}), "d")


def list_all_documents(driver: Any) -> list[dict]:
    """Return all Documents with their stored fields (backfill scan)."""
    rows = execute(driver, "MATCH (d:Document) RETURN d")
    return [node for row in rows if (node := _node(row, "d")) is not None]


def list_pending_documents(driver: Any) -> list[dict]:
    """Return all PENDING Documents with their stored fields."""
    rows = execute(driver, "MATCH (d:Document {vector_status: 'PENDING'}) RETURN d")
    return [node for row in rows if (node := _node(row, "d")) is not None]


def list_documents_by_client(driver: Any, client_id: str) -> list[dict]:
    """Return one client's Documents, newest first."""
    rows = execute(driver, "MATCH (c:Client {id: $client_id})-[:HAS_DOCUMENT]->(d:Document) RETURN d ORDER BY d.created_at DESC", {"client_id": client_id})
    return [node for row in rows if (node := _node(row, "d")) is not None]


def set_document_status(driver: Any, document_id: str, vector_status: str) -> dict | None:
    """Set a Document vector_status to PENDING or ACTIVE and return it."""
    if vector_status not in VALID_STATUSES:
        raise ValueError("vector_status must be PENDING or ACTIVE")
    row = execute_single(driver, "MATCH (d:Document {id: $id}) SET d.vector_status = $vector_status RETURN d", {"id": document_id, "vector_status": vector_status})
    return _node(row, "d")


def mark_document_active(driver: Any, document_id: str) -> dict | None:
    """Flip a Document to ACTIVE."""
    return set_document_status(driver, document_id, "ACTIVE")


def mark_document_pending(driver: Any, document_id: str) -> dict | None:
    """Flip a Document to PENDING."""
    return set_document_status(driver, document_id, "PENDING")

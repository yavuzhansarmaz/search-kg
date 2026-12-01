"""Document HTTP endpoints."""

import json
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.repositories import client_repo, document_repo
from app.routers.auth import require_api_key
from app.schemas.document import Document, DocumentCreate, DocumentRead
from app.services import document_service
from app.services.indexing_service import ServiceUnavailableError

router = APIRouter(dependencies=[Depends(require_api_key)])


def _read(node: dict) -> dict:
    """Project a stored document node to the list shape with parsed fields."""
    raw = node.get("extracted_fields_json", node.get("extracted_fields", {}))
    parsed = dict(raw) if isinstance(raw, dict) else {}
    if isinstance(raw, str):
        try:
            loaded = json.loads(raw or "{}")
            parsed = dict(loaded) if isinstance(loaded, dict) else {}
        except ValueError:
            parsed = {}
    created = node.get("created_at", "")
    return {"id": str(node["id"]), "client_id": str(node["client_id"]), "title": node["title"], "type": node["type"], "summary": node["summary"], "extracted_fields": parsed, "created_at": created.isoformat() if hasattr(created, "isoformat") else str(created), "vector_status": node.get("vector_status", "")}


@router.get("/clients/{client_id}/documents", response_model=list[DocumentRead])
def list_documents(client_id: str, request: Request) -> Any:
    """Return one client's documents newest first, or 404 for an unknown client."""
    driver: Any = getattr(request.app.state, "neo4j_driver", None)
    try:
        client = client_repo.get_client_by_id(driver, client_id)
        if client is None:
            return JSONResponse(status_code=404, content={"detail": "client not found"})
        return [_read(node) for node in document_repo.list_documents_by_client(driver, client_id)]
    except Exception:
        return JSONResponse(status_code=503, content={"detail": "database unavailable"})


@router.post("/clients/{client_id}/documents", status_code=201, response_model=Document)
def create_document(client_id: str, payload: DocumentCreate, request: Request) -> Any:
    """Create one document for a client through the ingestion pipeline."""
    driver: Any = getattr(request.app.state, "neo4j_driver", None)
    vector_store: Any = getattr(request.app.state, "vector_store", None)
    llm: Any = getattr(request.app.state, "llm_client", None)
    available = bool(getattr(request.app.state, "vector_store_available", False))
    try:
        body, status = document_service.create_document(driver, vector_store, llm, client_id, payload, vector_store_available=available)
    except document_service.DocumentNotFoundError:
        return JSONResponse(status_code=404, content={"detail": "client not found"})
    except ServiceUnavailableError as exc:
        return JSONResponse(status_code=503, content={"detail": exc.detail})
    return JSONResponse(status_code=status, content=body)

"""Document HTTP endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.routers.auth import require_api_key
from app.schemas.document import Document, DocumentCreate
from app.services import document_service
from app.services.indexing_service import ServiceUnavailableError

router = APIRouter(dependencies=[Depends(require_api_key)])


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

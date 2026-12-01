"""Client HTTP endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.routers.auth import require_api_key
from app.schemas.client import Client, ClientCreate
from app.services import client_service
from app.services.indexing_service import ServiceUnavailableError

router = APIRouter(dependencies=[Depends(require_api_key)])


@router.post("/clients", status_code=201, response_model=Client)
def create_client(payload: ClientCreate, request: Request) -> Any:
    """Create one client or resume its PENDING indexing."""
    driver: Any = getattr(request.app.state, "neo4j_driver", None)
    vector_store: Any = getattr(request.app.state, "vector_store", None)
    available = bool(getattr(request.app.state, "vector_store_available", False))
    try:
        created = client_service.create_client(driver, vector_store, payload, vector_store_available=available)
    except client_service.DuplicateClientError as exc:
        return JSONResponse(status_code=409, content={"detail": "client with this email already exists", "existing_id": exc.existing_id})
    except ServiceUnavailableError as exc:
        return JSONResponse(status_code=503, content={"detail": exc.detail})
    return JSONResponse(status_code=201, content=created)

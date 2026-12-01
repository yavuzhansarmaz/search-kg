"""Client HTTP endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.repositories import client_repo
from app.routers.auth import require_api_key
from app.schemas.client import Client, ClientCreate, ClientRead
from app.services import client_service
from app.services.indexing_service import ServiceUnavailableError

router = APIRouter(dependencies=[Depends(require_api_key)])


def _read(node: dict) -> dict:
    """Project a stored client node to the read shape with vector_status."""
    return {"id": str(node["id"]), "first_name": node["first_name"], "last_name": node["last_name"], "email": node["email"], "description": node.get("description", ""), "social_links": list(node.get("social_links") or []), "vector_status": node.get("vector_status", "")}


@router.get("/clients", response_model=list[ClientRead])
def list_clients(request: Request) -> Any:
    """Return all clients sorted by last_name, first_name, including PENDING."""
    driver: Any = getattr(request.app.state, "neo4j_driver", None)
    try:
        return [_read(node) for node in client_repo.list_clients(driver)]
    except Exception:
        return JSONResponse(status_code=503, content={"detail": "database unavailable"})


@router.get("/clients/{client_id}", response_model=ClientRead)
def get_client(client_id: str, request: Request) -> Any:
    """Return one client by id, or 404 when it does not exist."""
    driver: Any = getattr(request.app.state, "neo4j_driver", None)
    try:
        node = client_repo.get_client_by_id(driver, client_id)
    except Exception:
        return JSONResponse(status_code=503, content={"detail": "database unavailable"})
    if node is None:
        return JSONResponse(status_code=404, content={"detail": "client not found"})
    return _read(node)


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

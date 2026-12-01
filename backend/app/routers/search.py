"""Search HTTP endpoint."""

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from app.routers.auth import require_api_key
from app.schemas.search import SearchResult
from app.services import search_service
from app.services.indexing_service import ServiceUnavailableError

router = APIRouter(dependencies=[Depends(require_api_key)])


@router.get("/search", response_model=list[SearchResult], response_model_exclude_none=True)
def search(q: str = Query(...), request: Request = None) -> Any:
    """Run one semantic search over clients and documents."""
    if not q.strip():
        return JSONResponse(status_code=422, content={"detail": "q must not be empty"})
    driver: Any = getattr(request.app.state, "neo4j_driver", None)
    vector_store: Any = getattr(request.app.state, "vector_store", None)
    available = bool(getattr(request.app.state, "vector_store_available", False))
    try:
        return search_service.search(driver, vector_store, q, vector_store_available=available)
    except ServiceUnavailableError as exc:
        return JSONResponse(status_code=503, content={"detail": exc.detail})

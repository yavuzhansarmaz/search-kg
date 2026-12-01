"""Chat HTTP endpoint."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.routers.auth import require_api_key
from app.schemas.chat import ChatRequest, ChatResponse
from app.services import chat_service
from app.services.indexing_service import ServiceUnavailableError

router = APIRouter(dependencies=[Depends(require_api_key)])


@router.post("/chat", response_model=ChatResponse, response_model_exclude_none=True)
def chat(payload: ChatRequest, request: Request) -> Any:
    """Answer one question over the shared semantic search pipeline."""
    driver: Any = getattr(request.app.state, "neo4j_driver", None)
    vector_store: Any = getattr(request.app.state, "vector_store", None)
    llm: Any = getattr(request.app.state, "llm_client", None)
    available = bool(getattr(request.app.state, "vector_store_available", False))
    try:
        return chat_service.chat(driver, vector_store, llm, payload.question, vector_store_available=available)
    except ServiceUnavailableError as exc:
        return JSONResponse(status_code=503, content={"detail": exc.detail})

"""Unauthenticated Neo4j-only health check."""

import logging
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.repositories.driver import ping

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/health")
def health(request: Request) -> JSONResponse:
    """Return the exact PLAN.md section 2 health body for Neo4j reachability."""
    driver: Any = getattr(request.app.state, "neo4j_driver", None)
    try:
        ok = driver is not None and ping(driver)
    except Exception:
        logger.exception("Neo4j health check failed")
        ok = False
    if ok:
        return JSONResponse(status_code=200, content={"status": "ok", "neo4j": "ok"})
    return JSONResponse(status_code=503, content={"status": "unavailable", "neo4j": "unavailable"})

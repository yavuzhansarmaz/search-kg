"""FastAPI application wiring only."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.clients.gemini_client import GeminiClient
from app.clients.pinecone_client import PineconeClient
from app.repositories.driver import create_driver
from app.repositories.schema import bootstrap_schema
from app.services.indexing_service import RECONCILE_INTERVAL_SECONDS, run_background_loop
from app.routers import chat as chat_router_module
from app.routers import clients as clients_router_module
from app.routers import documents as documents_router_module
from app.routers import health as health_router_module
from app.routers import search as search_router_module
from app.settings import get_settings

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Create the driver, bootstrap the schema, verify Pinecone, and close on shutdown."""
    settings = get_settings()
    created_driver = False
    if getattr(app.state, "neo4j_driver", None) is None and settings.neo4j_uri:
        try:
            app.state.neo4j_driver = create_driver(settings)
            created_driver = True
        except Exception:
            logger.exception("Neo4j driver creation failed; /health will report unavailable")
    if getattr(app.state, "neo4j_driver", None) is not None:
        try:
            bootstrap_schema(app.state.neo4j_driver)
        except Exception:
            logger.exception("Neo4j schema bootstrap failed; /health will report unavailable")
    if getattr(app.state, "llm_client", None) is None:
        app.state.llm_client = GeminiClient(api_key=settings.gemini_api_key, model=settings.gemini_model)
    vector_store = getattr(app.state, "vector_store", None)
    if vector_store is None:
        vector_store = PineconeClient(api_key=settings.pinecone_api_key)
        app.state.vector_store = vector_store
    try:
        app.state.vector_store_available = bool(vector_store.verify_index())
    except Exception:
        logger.exception("Pinecone index verification failed")
        app.state.vector_store_available = False
    background_task = None
    driver = getattr(app.state, "neo4j_driver", None)
    if driver is not None:
        background_task = asyncio.create_task(run_background_loop(driver, vector_store, vector_store_available=bool(app.state.vector_store_available), interval_seconds=float(getattr(app.state, "background_interval_seconds", RECONCILE_INTERVAL_SECONDS)), now_factory=getattr(app.state, "background_now_factory", None)))
        app.state.background_task = background_task
    try:
        yield
    finally:
        if background_task is not None:
            background_task.cancel()
            with suppress(asyncio.CancelledError):
                await background_task
        if created_driver and getattr(app.state, "neo4j_driver", None) is not None:
            try:
                app.state.neo4j_driver.close()
            except Exception:
                logger.exception("Neo4j driver close failed")


def create_app(neo4j_driver: Any = None, vector_store: Any = None, llm_client: Any = None) -> FastAPI:
    """Create and configure the FastAPI application, optionally with injected fakes."""
    settings = get_settings()
    app = FastAPI(title="Search KG API", description="Semantic search over wealth clients and their documents. Every endpoint except GET /health requires the X-API-Key header; use the Swagger Authorize button with the ApiKeyAuth scheme.", version="1.0.0", lifespan=lifespan)
    origins = list(dict.fromkeys([settings.frontend_origin, "http://localhost:3000", "http://localhost:8000"]))
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.neo4j_driver = neo4j_driver
    app.state.vector_store = vector_store
    app.state.llm_client = llm_client
    app.state.vector_store_available = False
    app.state.background_task = None
    app.state.background_interval_seconds = RECONCILE_INTERVAL_SECONDS
    app.state.background_now_factory = None
    app.include_router(health_router_module.router)
    app.include_router(clients_router_module.router)
    app.include_router(documents_router_module.router)
    app.include_router(search_router_module.router)
    app.include_router(chat_router_module.router)
    return app


app = create_app()

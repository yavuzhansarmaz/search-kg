"""Neo4j driver factory and transient-retry execution helper."""

import logging
from typing import Any, Callable

from neo4j import GraphDatabase
from neo4j.exceptions import ServiceUnavailable, SessionExpired

logger = logging.getLogger(__name__)

TRANSIENT_ERRORS = (SessionExpired, ServiceUnavailable)
MAX_CONNECTION_LIFETIME = 3000
LIVENESS_CHECK_TIMEOUT = 300


def create_driver(settings: Any, driver_factory: Callable[..., Any] = GraphDatabase.driver) -> Any:
    """Create the single shared Neo4j driver with the PLAN.md section 2 settings."""
    return driver_factory(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password),
        max_connection_lifetime=MAX_CONNECTION_LIFETIME,
        liveness_check_timeout=LIVENESS_CHECK_TIMEOUT,
        keep_alive=True,
    )


def _record_to_dict(record: Any) -> dict:
    """Convert one Neo4j record to a plain dict."""
    if hasattr(record, "data"):
        return dict(record.data())
    return dict(record)


def execute(driver: Any, cypher: str, parameters: dict | None = None) -> list[dict]:
    """Run parameterised Cypher, retrying one transient session failure exactly once."""
    params = parameters or {}
    for attempt in range(2):
        try:
            with driver.session() as session:
                result = session.run(cypher, **params)
                return [_record_to_dict(record) for record in result]
        except TRANSIENT_ERRORS:
            if attempt == 1:
                raise
            logger.warning("Transient Neo4j failure; retrying once.")
    return []


def execute_single(driver: Any, cypher: str, parameters: dict | None = None) -> dict | None:
    """Run parameterised Cypher and return the first record dict, if any."""
    rows = execute(driver, cypher, parameters)
    return rows[0] if rows else None


def ping(driver: Any) -> bool:
    """Return True when Neo4j answers a RETURN 1 probe."""
    rows = execute(driver, "RETURN 1 AS value")
    return bool(rows) and rows[0].get("value") == 1

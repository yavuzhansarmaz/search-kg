"""SystemHeartbeat Cypher only; all statements are parameterised where needed."""

from typing import Any

from app.repositories.driver import execute, execute_single


def get_heartbeat_last_seen(driver: Any) -> Any:
    """Return the stored SystemHeartbeat last_seen value, or None."""
    row = execute_single(driver, 'MATCH (h:SystemHeartbeat {id: "system"}) RETURN h.last_seen AS last_seen')
    return row.get("last_seen") if row else None


def write_heartbeat(driver: Any) -> None:
    """Write the singleton SystemHeartbeat node with the database clock."""
    execute(driver, 'MERGE (h:SystemHeartbeat {id: "system"}) SET h.last_seen = datetime()')

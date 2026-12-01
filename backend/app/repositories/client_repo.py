"""Client Cypher only; all statements are parameterised."""

from typing import Any

from app.repositories.driver import execute, execute_single

VALID_STATUSES = ("PENDING", "ACTIVE")


def _node(row: dict | None, key: str) -> dict | None:
    """Return a node dict from a query row, if present."""
    if row is None:
        return None
    value = row.get(key)
    return dict(value) if value is not None else None


def create_client(driver: Any, *, client_id: str, first_name: str, last_name: str, email: str, description: str = "", social_links: list | None = None, vector_status: str = "PENDING") -> dict | None:
    """Create one Client node and return its properties."""
    row = execute_single(driver, "CREATE (c:Client {id: $id, first_name: $first_name, last_name: $last_name, email: $email, description: $description, social_links: $social_links, vector_status: $vector_status}) RETURN c", {"id": client_id, "first_name": first_name, "last_name": last_name, "email": email, "description": description, "social_links": list(social_links or []), "vector_status": vector_status})
    return _node(row, "c")


def get_client_by_id(driver: Any, client_id: str) -> dict | None:
    """Return one Client by id, or None."""
    return _node(execute_single(driver, "MATCH (c:Client {id: $id}) RETURN c", {"id": client_id}), "c")


def get_client_by_email(driver: Any, email: str) -> dict | None:
    """Return one Client by email, or None."""
    return _node(execute_single(driver, "MATCH (c:Client {email: $email}) RETURN c", {"email": email}), "c")


def list_pending_clients(driver: Any) -> list[dict]:
    """Return all PENDING Clients with their stored fields."""
    rows = execute(driver, "MATCH (c:Client {vector_status: 'PENDING'}) RETURN c")
    return [node for row in rows if (node := _node(row, "c")) is not None]


def list_clients(driver: Any) -> list[dict]:
    """Return all Clients sorted by last_name, then first_name."""
    rows = execute(driver, "MATCH (c:Client) RETURN c ORDER BY c.last_name, c.first_name")
    return [node for row in rows if (node := _node(row, "c")) is not None]


def set_client_status(driver: Any, client_id: str, vector_status: str) -> dict | None:
    """Set a Client vector_status to PENDING or ACTIVE and return it."""
    if vector_status not in VALID_STATUSES:
        raise ValueError("vector_status must be PENDING or ACTIVE")
    row = execute_single(driver, "MATCH (c:Client {id: $id}) SET c.vector_status = $vector_status RETURN c", {"id": client_id, "vector_status": vector_status})
    return _node(row, "c")


def mark_client_active(driver: Any, client_id: str) -> dict | None:
    """Flip a Client to ACTIVE."""
    return set_client_status(driver, client_id, "ACTIVE")


def mark_client_pending(driver: Any, client_id: str) -> dict | None:
    """Flip a Client to PENDING."""
    return set_client_status(driver, client_id, "PENDING")

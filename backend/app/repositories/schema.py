"""Idempotent Neo4j schema bootstrap."""

from typing import Any

from app.repositories.driver import execute

STATEMENTS: tuple[str, ...] = (
    "CREATE CONSTRAINT client_id_unique IF NOT EXISTS FOR (c:Client) REQUIRE c.id IS UNIQUE",
    "CREATE CONSTRAINT client_email_unique IF NOT EXISTS FOR (c:Client) REQUIRE c.email IS UNIQUE",
    "CREATE CONSTRAINT document_id_unique IF NOT EXISTS FOR (d:Document) REQUIRE d.id IS UNIQUE",
    "CREATE INDEX document_sha256_index IF NOT EXISTS FOR (d:Document) ON (d.sha256)",
)


def bootstrap_schema(driver: Any) -> None:
    """Create all constraints and indexes; safe to run repeatedly."""
    for statement in STATEMENTS:
        execute(driver, statement)

"""Smoke tests for the Phase 0 application skeleton."""

from fastapi.testclient import TestClient

from app.main import app


def test_app_serves_docs_with_no_business_routes() -> None:
    """The app serves framework docs plus the health and clients routes."""
    client = TestClient(app)
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths) == {"/health", "/clients", "/clients/{client_id}", "/clients/{client_id}/documents", "/search", "/chat"}

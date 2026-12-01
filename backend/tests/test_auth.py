"""API-key auth tests for gd-edge-010 and gd-edge-011."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import get_settings
from tests.conftest import load_golden
from tests.test_clients import AUTH, FakeDriver, FakeVectorStore


def _edge(case_id):
    """Return one golden edge case by id."""
    return next(case for case in load_golden("edge_cases.json")["cases"] if case["id"] == case_id)


@pytest.fixture()
def harness(monkeypatch):
    """Yield a test client backed by fakes with a configured API key."""
    monkeypatch.setenv("API_KEY", AUTH["X-API-Key"])
    get_settings.cache_clear()
    app = create_app(neo4j_driver=FakeDriver(), vector_store=FakeVectorStore())
    with TestClient(app) as client:
        yield client, app
    get_settings.cache_clear()


def _payload():
    """Return a minimal valid client payload."""
    return {"first_name": "Ann", "last_name": "Lee", "email": "ann@example.com"}


def test_gd_edge_010_missing_key_401_and_health_open(harness):
    """gd-edge-010: a missing key returns 401 on POST /clients while health stays open."""
    client, _app = harness
    case = _edge("gd-edge-010")
    assert client.post("/clients", json=_payload()).status_code == case["expected"]["status"]
    assert client.get("/health").status_code == 200


def test_gd_edge_011_wrong_key_401_and_health_open(harness):
    """gd-edge-011: a wrong key returns 401 on POST /clients while health stays open."""
    client, _app = harness
    case = _edge("gd-edge-011")
    headers = case["input"]["headers"]
    assert client.post("/clients", json=_payload(), headers=headers).status_code == case["expected"]["status"]
    assert client.get("/health").status_code == 200


def test_valid_key_passes_auth(harness):
    """A correct key reaches the protected clients endpoint."""
    client, _app = harness
    assert client.post("/clients", json=_payload(), headers=AUTH).status_code == 201


def test_empty_configured_key_still_401(monkeypatch):
    """An unset API_KEY never opens protected endpoints."""
    monkeypatch.setenv("API_KEY", "")
    get_settings.cache_clear()
    app = create_app(neo4j_driver=FakeDriver(), vector_store=FakeVectorStore())
    with TestClient(app) as client:
        assert client.post("/clients", json=_payload()).status_code == 401
        assert client.post("/clients", json=_payload(), headers={"X-API-Key": ""}).status_code == 401
        assert client.post("/clients", json=_payload(), headers={"X-API-Key": "anything"}).status_code == 401
        assert client.get("/health").status_code == 200
    get_settings.cache_clear()


def test_openapi_defines_api_key_auth_scheme(harness):
    """The OpenAPI document exposes the ApiKeyAuth scheme for Swagger Authorize."""
    client, _app = harness
    spec = client.get("/openapi.json").json()
    scheme = spec["components"]["securitySchemes"]["ApiKeyAuth"]
    assert scheme["type"] == "apiKey" and scheme["name"] == "X-API-Key" and scheme["in"] == "header"
    operation = spec["paths"]["/clients"]["post"]
    assert operation["security"] == [{"ApiKeyAuth": []}]
    assert "security" not in spec["paths"]["/health"]["get"]

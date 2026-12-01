"""Comprehensive API-key auth matrix for every protected endpoint."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import get_settings
from tests.test_clients import AUTH, FakeDriver, FakeVectorStore

JOHN_ID = "11111111-1111-4111-8111-111111111111"
WRONG = {"X-API-Key": "wrong-key"}


class FakeLLM:
    """Fake Gemini client for chat calls that reach the answer step."""

    def answer_question(self, question, context):
        """Return a fixed answer built from the question."""
        return "fake answer"

    def extract_document(self, *args, **kwargs):
        """Return a minimal valid extraction if document creation reaches Gemini."""
        return {"type": "other", "extracted_fields": {"note": "x"}, "summary": "summary"}


def _requests(client, headers):
    """Return one callable per protected endpoint, invoked with the given headers."""
    return [
        ("POST /clients", lambda: client.post("/clients", json={"first_name": "Ann", "last_name": "Lee", "email": "ann@example.com"}, headers=headers)),
        ("GET /clients", lambda: client.get("/clients", headers=headers)),
        ("GET /clients/{id}", lambda: client.get(f"/clients/{JOHN_ID}", headers=headers)),
        ("GET /clients/{id}/documents", lambda: client.get(f"/clients/{JOHN_ID}/documents", headers=headers)),
        ("POST /clients/{id}/documents", lambda: client.post(f"/clients/{JOHN_ID}/documents", json={"title": "T", "content": "hello"}, headers=headers)),
        ("GET /search", lambda: client.get("/search", params={"q": "WealthPlatform"}, headers=headers)),
        ("POST /chat", lambda: client.post("/chat", json={"question": "Who is John?"}, headers=headers)),
    ]


def _make_client(monkeypatch, api_key):
    """Build a test client with fakes and the given configured API key."""
    monkeypatch.setenv("API_KEY", api_key)
    get_settings.cache_clear()
    app = create_app(neo4j_driver=FakeDriver(), vector_store=FakeVectorStore(), llm_client=FakeLLM())
    return TestClient(app)


@pytest.fixture()
def harness(monkeypatch):
    """Yield a test client backed by fakes with a configured API key."""
    with _make_client(monkeypatch, AUTH["X-API-Key"]) as client:
        yield client
    get_settings.cache_clear()


def test_missing_key_401_on_every_protected_endpoint(harness):
    """Missing X-API-Key returns 401 on every protected endpoint."""
    for name, call in _requests(harness, None):
        assert call().status_code == 401, name


def test_wrong_key_401_on_every_protected_endpoint(harness):
    """Wrong X-API-Key returns 401 on every protected endpoint."""
    for name, call in _requests(harness, WRONG):
        assert call().status_code == 401, name


def test_correct_key_not_401_on_every_protected_endpoint(harness):
    """Correct X-API-Key is never rejected with 401 on any protected endpoint."""
    for name, call in _requests(harness, AUTH):
        assert call().status_code != 401, name


def test_health_open_without_and_with_wrong_key(harness):
    """GET /health stays 200-path open with no key and with a wrong key."""
    assert harness.get("/health").status_code == 200
    assert harness.get("/health", headers=WRONG).status_code == 200
    assert harness.get("/health", headers=AUTH).status_code == 200


def test_empty_configured_api_key_401_on_every_protected_endpoint(monkeypatch):
    """An empty configured API_KEY rejects every protected call with 401."""
    with _make_client(monkeypatch, "") as client:
        for name, call in _requests(client, None):
            assert call().status_code == 401, name
        for name, call in _requests(client, WRONG):
            assert call().status_code == 401, name
        for name, call in _requests(client, {"X-API-Key": ""}):
            assert call().status_code == 401, name
        assert client.get("/health").status_code == 200
    get_settings.cache_clear()


def test_swagger_api_key_auth_scheme_and_operation_security(harness):
    """OpenAPI exposes ApiKeyAuth and protects every non-health operation."""
    spec = harness.get("/openapi.json").json()
    scheme = spec["components"]["securitySchemes"]["ApiKeyAuth"]
    assert scheme == {"type": "apiKey", "name": "X-API-Key", "in": "header"}
    for path, operations in spec["paths"].items():
        for method, operation in operations.items():
            if path == "/health":
                assert "security" not in operation
            else:
                assert operation["security"] == [{"ApiKeyAuth": []}], f"{method} {path}"

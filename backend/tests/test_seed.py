"""Offline seed and Pinecone index-script tests with fake HTTP and SDK clients."""

import importlib.util
import json
import pathlib

import httpx
import pytest

ROOT = pathlib.Path(__file__).parents[1]


def _load(name: str):
    """Load one backend script module by file path."""
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


seed_mod = _load("seed")
pinecone_mod = _load("create_pinecone_index")


class FakePinecone:
    """In-memory Pinecone client recording index creation."""

    def __init__(self):
        """Start with no indexes."""
        self.indexes = {}
        self.create_calls = 0

    def has_index(self, name):
        """Return whether the named index exists."""
        return name in self.indexes

    def describe_index(self, name):
        """Return the stored index description."""
        return self.indexes[name]

    def create_index(self, name, dimension, metric, spec=None):
        """Record one index creation."""
        self.create_calls += 1
        self.indexes[name] = {"dimension": dimension, "metric": metric}


def test_seed_loads_golden_john_doe_utility_bill():
    """Seed payloads derive from the golden John Doe client and utility bill."""
    client, document = seed_mod.load_seed_data()
    assert client["email"] == "john.doe@wealthplatform.com"
    assert document["title"] == "Utility Bill - March 2024"
    assert "British Gas" in document["content"]
    assert not any(key.startswith("_") for key in {**client, **document})


def test_seed_twice_is_idempotent():
    """A second seed run reports already seeded and creates nothing new."""
    state = {"clients": 0, "documents": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        """Serve one fake seed API request."""
        assert request.headers["x-api-key"] == "test-key"
        if request.url.path == "/clients":
            if state["clients"]:
                return httpx.Response(409, json={"detail": "client with this email already exists", "existing_id": "client-1"})
            state["clients"] += 1
            return httpx.Response(201, json={"id": "client-1", **json.loads(request.content)})
        if request.url.path == "/clients/client-1/documents":
            if state["documents"]:
                return httpx.Response(200, json={"id": "doc-1", "duplicate": True})
            state["documents"] += 1
            return httpx.Response(201, json={"id": "doc-1", "duplicate": False})
        return httpx.Response(404, json={"detail": "not found"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        first = seed_mod.seed(client, "http://test", "test-key")
        second = seed_mod.seed(client, "http://test", "test-key")
    assert (first["client"], first["document"]) == ("created", "created")
    assert (second["client"], second["document"]) == ("already seeded", "already seeded")
    assert state == {"clients": 1, "documents": 1}


def test_seed_requires_env(monkeypatch):
    """Seed exits non-zero without API_BASE_URL and API_KEY."""
    monkeypatch.delenv("API_BASE_URL", raising=False)
    monkeypatch.delenv("API_KEY", raising=False)
    assert seed_mod.main() == 2


def test_pinecone_ensure_index_twice_creates_once():
    """Running the index check twice creates search-kg only once."""
    fake = FakePinecone()
    assert pinecone_mod.ensure_index(fake) == "created"
    assert pinecone_mod.ensure_index(fake) == "exists"
    assert fake.create_calls == 1
    assert fake.indexes["search-kg"] == {"dimension": 1024, "metric": "cosine"}


def test_pinecone_main_requires_key(monkeypatch):
    """The index script exits non-zero without PINECONE_API_KEY."""
    monkeypatch.delenv("PINECONE_API_KEY", raising=False)
    assert pinecone_mod.main() == 2


def test_pinecone_main_with_fake_factory(monkeypatch):
    """The index script succeeds twice through an injected fake factory."""
    fake = FakePinecone()
    monkeypatch.setenv("PINECONE_API_KEY", "test-key")
    assert pinecone_mod.main(client_factory=lambda api_key: fake) == 0
    assert pinecone_mod.main(client_factory=lambda api_key: fake) == 0
    assert fake.create_calls == 1

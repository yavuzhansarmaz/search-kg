"""Health endpoint tests using a fake Neo4j driver."""

from fastapi.testclient import TestClient

from app.clients.pinecone_client import PineconeClient
from app.main import create_app


class FakeRecord(dict):
    """Dict record with a Neo4j-like data method."""

    def data(self):
        """Return the record as a dict."""
        return dict(self)


class FakeSession:
    """Fake Neo4j session delegating to its driver handler."""

    def __init__(self, driver):
        """Store the owning fake driver."""
        self.driver = driver

    def __enter__(self):
        """Enter the fake session context."""
        return self

    def __exit__(self, *exc):
        """Exit the fake session context."""
        return False

    def run(self, cypher, **parameters):
        """Record the call and delegate to the driver handler."""
        self.driver.calls.append((cypher, parameters))
        return self.driver.handler(cypher, parameters)


class FakeDriver:
    """Fake Neo4j driver with a configurable run handler."""

    def __init__(self, handler):
        """Store the handler and the recorded calls."""
        self.handler = handler
        self.calls = []
        self.closed = False

    def session(self):
        """Return a fake session."""
        return FakeSession(self)

    def close(self):
        """Mark the fake driver closed."""
        self.closed = True


class SpyVectorStore:
    """Vector-store spy that health must never call after startup."""

    available = True

    def __init__(self):
        """Initialise call counters."""
        self.verify_calls = 0
        self.forbidden_calls = 0

    def verify_index(self):
        """Record a startup verification call."""
        self.verify_calls += 1
        return True

    def embed(self, *args, **kwargs):
        """Record a forbidden health-time call."""
        self.forbidden_calls += 1

    def upsert(self, *args, **kwargs):
        """Record a forbidden health-time call."""
        self.forbidden_calls += 1

    def query(self, *args, **kwargs):
        """Record a forbidden health-time call."""
        self.forbidden_calls += 1


class SpyGemini:
    """Gemini spy that health must never call."""

    def __init__(self):
        """Initialise the call counter."""
        self.calls = 0

    def generate(self, *args, **kwargs):
        """Record a forbidden health-time call."""
        self.calls += 1


def _ok_handler(cypher, parameters):
    """Return a RETURN 1 answer."""
    return [FakeRecord(value=1)]


def _failing_handler(cypher, parameters):
    """Raise as an unreachable Neo4j would."""
    raise RuntimeError("neo4j down")


def test_health_ok_exact_body_and_no_external_calls() -> None:
    """Neo4j answering yields the exact 200 body without Pinecone or Gemini calls."""
    vector_store = SpyVectorStore()
    gemini = SpyGemini()
    app = create_app(neo4j_driver=FakeDriver(_ok_handler), vector_store=vector_store)
    app.state.gemini_client = gemini
    with TestClient(app) as client:
        vector_store.verify_calls = 0
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "neo4j": "ok"}
    assert vector_store.verify_calls == 0
    assert vector_store.forbidden_calls == 0
    assert gemini.calls == 0


def test_health_unavailable_exact_body_and_no_external_calls() -> None:
    """Neo4j raising yields the exact 503 body without Pinecone or Gemini calls."""
    vector_store = SpyVectorStore()
    gemini = SpyGemini()
    app = create_app(neo4j_driver=FakeDriver(_failing_handler), vector_store=vector_store)
    app.state.gemini_client = gemini
    with TestClient(app) as client:
        vector_store.verify_calls = 0
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "neo4j": "unavailable"}
    assert vector_store.verify_calls == 0
    assert vector_store.forbidden_calls == 0
    assert gemini.calls == 0


class FakePinecone:
    """Fake Pinecone SDK client with configurable index state."""

    def __init__(self, names, dimension):
        """Store fake index names and dimension."""
        self.names = names
        self.dimension = dimension

    def has_index(self, name):
        """Return whether the fake index exists."""
        return name in self.names

    def describe_index(self, name):
        """Return a fake index description."""
        return {"name": name, "dimension": self.dimension}


def test_pinecone_verify_missing_key_never_contacts_sdk() -> None:
    """Missing API key returns False without building an SDK client."""
    calls = []
    client = PineconeClient(api_key="", pinecone_factory=lambda **kw: calls.append(kw))
    assert client.verify_index() is False
    assert client.available is False
    assert calls == []


def test_pinecone_verify_ok_missing_index_and_wrong_dimension() -> None:
    """Verification passes only for search-kg at dimension 1024."""
    ok = PineconeClient(api_key="k", pinecone_factory=lambda **kw: FakePinecone(["search-kg"], 1024))
    assert ok.verify_index() is True and ok.available is True
    missing = PineconeClient(api_key="k", pinecone_factory=lambda **kw: FakePinecone([], 1024))
    assert missing.verify_index() is False and missing.available is False
    wrong = PineconeClient(api_key="k", pinecone_factory=lambda **kw: FakePinecone(["search-kg"], 768))
    assert wrong.verify_index() is False and wrong.available is False


def test_health_no_driver_is_unavailable_without_api_key() -> None:
    """A missing driver yields 503 and no X-API-Key is required."""
    app = create_app(vector_store=SpyVectorStore())
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "neo4j": "unavailable"}

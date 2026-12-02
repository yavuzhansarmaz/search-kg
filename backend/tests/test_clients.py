"""Client endpoint tests with fake Neo4j and Pinecone, loaded from the golden dataset."""

import uuid

import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ConstraintError

from app.main import create_app
from app.settings import get_settings
from tests.conftest import load_golden

API_KEY = "test-api-key"
AUTH = {"X-API-Key": API_KEY}


class FakeRecord(dict):
    """Dict record with a Neo4j-like data method."""

    def data(self):
        """Return the record as a dict."""
        return dict(self)


class FakeSession:
    """Fake Neo4j session delegating to its driver."""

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
        """Delegate to the fake driver handler."""
        return self.driver.handle(cypher, parameters)


class FakeDriver:
    """In-memory fake Neo4j driver storing Client nodes by id and email."""

    def __init__(self):
        """Initialise the empty node store and failure flags."""
        self.nodes = {}
        self.calls = []
        self.fail_on_status = False
        self.hide_first_email_lookup = False
        self._email_lookups = 0

    def session(self):
        """Return a fake session."""
        return FakeSession(self)

    def close(self):
        """Close the fake driver."""

    def handle(self, cypher, parameters):
        """Answer the client repository Cypher statements from the node store."""
        self.calls.append((cypher, parameters))
        if cypher.startswith(("CREATE CONSTRAINT", "CREATE INDEX")):
            return []
        if "RETURN 1" in cypher:
            return [FakeRecord(value=1)]
        if "CREATE (c:Client" in cypher:
            if any(node["email"] == parameters["email"] for node in self.nodes.values()):
                raise ConstraintError("email already exists")
            node = {"id": parameters["id"], "first_name": parameters["first_name"], "last_name": parameters["last_name"], "email": parameters["email"], "description": parameters["description"], "social_links": list(parameters["social_links"]), "vector_status": parameters["vector_status"]}
            self.nodes[node["id"]] = node
            return [FakeRecord(c=dict(node))]
        if "{email: $email}" in cypher:
            self._email_lookups += 1
            if self.hide_first_email_lookup and self._email_lookups == 1:
                return []
            node = next((n for n in self.nodes.values() if n["email"] == parameters["email"]), None)
            return [FakeRecord(c=dict(node))] if node else []
        if "SET c.vector_status" in cypher:
            if self.fail_on_status:
                raise RuntimeError("neo4j down")
            node = self.nodes.get(parameters["id"])
            if node is None:
                return []
            node["vector_status"] = parameters["vector_status"]
            return [FakeRecord(c=dict(node))]
        if "{id: $id}" in cypher:
            node = self.nodes.get(parameters["id"])
            return [FakeRecord(c=dict(node))] if node else []
        return []


class FakeVectorStore:
    """Fake Pinecone store recording embed and upsert calls."""

    available = True

    def __init__(self):
        """Initialise call records and failure flags."""
        self.embed_calls = []
        self.upsert_calls = []
        self.query_calls = []
        self.fail_embed = False
        self.fail_upsert = False

    def verify_index(self):
        """Report the fake index as available."""
        return True

    def embed(self, text, input_type="passage"):
        """Record the text and return a deterministic 1024-dimension vector."""
        self.embed_calls.append(text)
        if self.fail_embed:
            raise RuntimeError("pinecone embed down")
        return [0.1] * 1024

    def upsert(self, vector_id, vector, metadata):
        """Record the upsert, optionally failing."""
        self.upsert_calls.append((vector_id, list(vector), dict(metadata)))
        if self.fail_upsert:
            raise RuntimeError("pinecone upsert down")

    def query(self, vector, top_k, filter=None):
        """Record the query and return no matches."""
        self.query_calls.append((vector, top_k, filter))
        return []


@pytest.fixture()
def harness(monkeypatch):
    """Yield a test client backed by fakes with a configured API key."""
    monkeypatch.setenv("API_KEY", API_KEY)
    get_settings.cache_clear()
    driver, store = FakeDriver(), FakeVectorStore()
    app = create_app(neo4j_driver=driver, vector_store=store)
    with TestClient(app) as client:
        yield client, app, driver, store
    get_settings.cache_clear()


def _payload(golden_client):
    """Build a create payload from one golden client without test-only fields."""
    return {key: golden_client[key] for key in ("first_name", "last_name", "email", "description", "social_links")}


def _edge(golden_loader, case_id):
    """Return one golden edge case by id."""
    return next(case for case in golden_loader("edge_cases.json")["cases"] if case["id"] == case_id)


def _seed_active(driver, golden_client):
    """Store one golden client directly as ACTIVE in the fake driver."""
    node = {key: golden_client[key] for key in ("id", "first_name", "last_name", "email", "description", "social_links")}
    node["vector_status"] = "ACTIVE"
    driver.nodes[node["id"]] = node
    return node


def test_all_golden_clients_create_201_shape_embedding_and_metadata(harness, golden_loader):
    """All five golden clients create with exact embedding text and upsert metadata."""
    client, _app, driver, store = harness
    schemas = golden_loader("schemas.json")["schemas"]["Client"]
    for golden in golden_loader("clients.json")["clients"]:
        embed_before, upsert_before = len(store.embed_calls), len(store.upsert_calls)
        response = client.post("/clients", json=_payload(golden), headers=AUTH)
        assert response.status_code == 201, response.text
        body = response.json()
        assert set(body) == set(schemas["required"])
        assert uuid.UUID(body["id"])
        for field in ("first_name", "last_name", "email", "description", "social_links"):
            assert body[field] == golden[field]
        assert "embedding" not in body and "vector_status" not in body
        assert store.embed_calls[embed_before:] == [golden["_expected_embedding_text"]]
        assert len(store.upsert_calls) == upsert_before + 1
        vector_id, _vector, metadata = store.upsert_calls[-1]
        assert vector_id == body["id"]
        assert metadata == {**golden["_expected_pinecone_metadata"], "client_id": body["id"]}
        stored = driver.nodes[body["id"]]
        assert stored["vector_status"] == "ACTIVE"
        assert "embedding" not in stored
    assert len(driver.nodes) == 5


def test_email_lowercased_before_storage_and_embedding(harness, golden_loader):
    """A mixed-case email is stored and embedded in its golden lowercase form."""
    client, _app, driver, store = harness
    golden = golden_loader("clients.json")["clients"][1]
    payload = _payload(golden)
    payload["email"] = golden["email"].upper()
    response = client.post("/clients", json=payload, headers=AUTH)
    assert response.status_code == 201
    assert response.json()["email"] == golden["email"]
    assert store.embed_calls == [golden["_expected_embedding_text"]]
    assert driver.nodes[response.json()["id"]]["email"] == golden["email"]


def test_defaults_trimming_and_social_link_cleanup(harness, golden_loader):
    """Omitted fields default and social links are trimmed, deduped, and order-preserved."""
    client, _app, _driver, _store = harness
    golden = golden_loader("clients.json")["clients"][0]
    minimal = client.post("/clients", json={"first_name": "  Ann ", "last_name": " Lee", "email": " Ann@Example.COM "}, headers=AUTH)
    assert minimal.status_code == 201
    assert minimal.json()["description"] == "" and minimal.json()["social_links"] == []
    assert minimal.json()["first_name"] == "Ann" and minimal.json()["email"] == "ann@example.com"
    payload = _payload(golden)
    payload["social_links"] = [" ", golden["social_links"][0], golden["social_links"][0], ""]
    cleaned = client.post("/clients", json={**payload, "email": "other@example.com"}, headers=AUTH)
    assert cleaned.status_code == 201
    assert cleaned.json()["social_links"] == golden["social_links"]


def test_gd_edge_004_invalid_email_422(harness, golden_loader):
    """gd-edge-004: an invalid email format returns 422 with no writes."""
    client, _app, driver, store = harness
    case = _edge(golden_loader, "gd-edge-004")
    response = client.post("/clients", json=case["input"], headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    assert driver.nodes == {} and store.embed_calls == []


def test_gd_edge_007_whitespace_first_name_422(harness, golden_loader):
    """gd-edge-007: a whitespace-only required string returns 422."""
    client, _app, driver, _store = harness
    case = _edge(golden_loader, "gd-edge-007")
    response = client.post("/clients", json=case["input"], headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    assert driver.nodes == {}


def test_gd_edge_006_active_duplicate_409_zero_embedding(harness, golden_loader):
    """gd-edge-006: a case-variant ACTIVE email returns 409 naming the existing id."""
    client, _app, driver, store = harness
    case = _edge(golden_loader, "gd-edge-006")
    golden = golden_loader("clients.json")["clients"][0]
    _seed_active(driver, golden)
    response = client.post("/clients", json=case["input"], headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    assert response.json()["existing_id"] == case["expected"]["existing_id"]
    assert store.embed_calls == [] and store.upsert_calls == []
    assert len(driver.nodes) == 1


def test_pinecone_upsert_failure_503_pending_then_resume_201(harness, golden_loader):
    """A failed upsert leaves PENDING, and the same POST resumes it with no second node."""
    client, _app, driver, store = harness
    golden = golden_loader("clients.json")["clients"][0]
    store.fail_upsert = True
    failed = client.post("/clients", json=_payload(golden), headers=AUTH)
    assert failed.status_code == 503
    assert failed.json() == {"detail": "vector store unavailable"}
    assert len(driver.nodes) == 1
    pending = next(iter(driver.nodes.values()))
    assert pending["vector_status"] == "PENDING"
    still_failing = client.post("/clients", json=_payload(golden), headers=AUTH)
    assert still_failing.status_code == 503
    assert len(driver.nodes) == 1
    assert driver.nodes[pending["id"]]["vector_status"] == "PENDING"
    store.fail_upsert = False
    resumed = client.post("/clients", json=_payload(golden), headers=AUTH)
    assert resumed.status_code == 201
    assert resumed.json()["id"] == pending["id"]
    assert len(driver.nodes) == 1
    assert driver.nodes[pending["id"]]["vector_status"] == "ACTIVE"
    assert len(store.upsert_calls) == 3
    assert {call[0] for call in store.upsert_calls} == {pending["id"]}


def test_embedding_failure_503_and_no_node(harness, golden_loader):
    """An embedding failure returns 503 naming the embedding service and writes nothing."""
    client, _app, driver, store = harness
    golden = golden_loader("clients.json")["clients"][0]
    store.fail_embed = True
    response = client.post("/clients", json=_payload(golden), headers=AUTH)
    assert response.status_code == 503
    assert response.json() == {"detail": "embedding service unavailable"}
    assert driver.nodes == {} and store.upsert_calls == []


def test_vector_store_unavailable_flag_503_without_sdk_calls(harness, golden_loader):
    """The Phase 1 unavailable flag returns 503 without any embed or upsert call."""
    client, app, driver, store = harness
    app.state.vector_store_available = False
    golden = golden_loader("clients.json")["clients"][0]
    response = client.post("/clients", json=_payload(golden), headers=AUTH)
    assert response.status_code == 503
    assert response.json() == {"detail": "vector store unavailable"}
    assert store.embed_calls == [] and store.upsert_calls == [] and driver.nodes == {}


def test_database_failure_on_active_flip_503_pending(harness, golden_loader):
    """A Neo4j failure at the ACTIVE flip returns 503 naming the database, node PENDING."""
    client, _app, driver, _store = harness
    driver.fail_on_status = True
    golden = golden_loader("clients.json")["clients"][0]
    response = client.post("/clients", json=_payload(golden), headers=AUTH)
    assert response.status_code == 503
    assert response.json() == {"detail": "database unavailable"}
    assert next(iter(driver.nodes.values()))["vector_status"] == "PENDING"


def test_constraint_violation_maps_to_same_409_check(harness, golden_loader):
    """A raced constraint violation re-checks the email and returns the ACTIVE 409."""
    client, _app, driver, store = harness
    case = _edge(golden_loader, "gd-edge-006")
    golden = golden_loader("clients.json")["clients"][0]
    _seed_active(driver, golden)
    driver.hide_first_email_lookup = True
    response = client.post("/clients", json=case["input"], headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    assert response.json()["existing_id"] == case["expected"]["existing_id"]
    assert len(driver.nodes) == 1


def test_pinecone_client_embed_upsert_query_behind_fake_sdk():
    """The real Pinecone client embeds at 1024, upserts, and queries via a fake SDK."""
    from app.clients.pinecone_client import PineconeClient

    calls = {}

    class FakeInference:
        """Fake Pinecone Inference endpoint."""

        def embed(self, model, inputs, parameters):
            """Record the embed call and return one 1024-dimension embedding."""
            calls["embed"] = (model, inputs, parameters)
            return {"data": [{"values": [0.1] * 1024}]}

    class FakeIndex:
        """Fake Pinecone index handle."""

        def upsert(self, vectors):
            """Record the upserted vectors."""
            calls["upsert"] = vectors

        def query(self, vector, top_k, filter, include_metadata):
            """Record the query and return one match."""
            calls["query"] = (vector, top_k, filter, include_metadata)
            return {"matches": [{"id": "x", "score": 0.9, "metadata": {"kind": "client"}}]}

    class FakeSdk:
        """Fake Pinecone SDK client."""

        inference = FakeInference()

        def Index(self, name):
            """Record the index name and return the fake index."""
            calls["index"] = name
            return FakeIndex()

    pinecone = PineconeClient(api_key="k", pinecone_factory=lambda **kw: FakeSdk())
    vector = pinecone.embed("hello")
    assert len(vector) == 1024
    assert calls["embed"][2]["dimension"] == 1024
    assert calls["embed"][2]["input_type"] == "passage"
    pinecone.embed("hello", input_type="query")
    assert calls["embed"][2]["input_type"] == "query"
    pinecone.upsert("id-1", vector, {"kind": "client"})
    assert calls["upsert"] == [("id-1", vector, {"kind": "client"})]
    assert pinecone.query(vector, top_k=5) == [{"id": "x", "score": 0.9, "metadata": {"kind": "client"}}]

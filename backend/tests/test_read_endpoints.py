"""Read endpoint tests with fake Neo4j, Pinecone, and Gemini, loaded from the golden dataset."""

import json

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import get_settings
from tests.conftest import load_golden

API_KEY = "test-api-key"
AUTH = {"X-API-Key": API_KEY}
CLIENTS = load_golden("clients.json")["clients"]
DOCUMENTS = load_golden("documents.json")["documents"]
CLIENT_KEYS = {"id", "first_name", "last_name", "email", "description", "social_links", "vector_status"}
DOC_KEYS = {"id", "client_id", "title", "type", "summary", "extracted_fields", "created_at", "vector_status"}
JOHN_ID = "11111111-1111-4111-8111-111111111111"


def edge(case_id):
    """Return one golden edge case by id."""
    return next(case for case in load_golden("edge_cases.json")["cases"] if case["id"] == case_id)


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
    """In-memory fake Neo4j driver storing Client and Document nodes."""

    def __init__(self):
        """Initialise node stores seeded from the golden dataset."""
        self.clients = {c["id"]: {"id": c["id"], "first_name": c["first_name"], "last_name": c["last_name"], "email": c["email"], "description": c["description"], "social_links": list(c["social_links"]), "vector_status": "ACTIVE"} for c in CLIENTS}
        self.documents = {d["id"]: {"id": d["id"], "client_id": d["client_id"], "title": d["title"], "content": d["content"], "sha256": d["sha256"], "type": d["type"], "extracted_fields_json": json.dumps(d["extracted_fields"]), "summary": d["summary"], "vector_status": d.get("vector_status", "ACTIVE"), "created_at": d["created_at"]} for d in DOCUMENTS}

    def session(self):
        """Return a fake session."""
        return FakeSession(self)

    def close(self):
        """Close the fake driver."""

    def handle(self, cypher, parameters):
        """Answer read and client-create Cypher from the node stores in query order."""
        if "CREATE (c:Client" in cypher:
            node = {"id": parameters["id"], "first_name": parameters["first_name"], "last_name": parameters["last_name"], "email": parameters["email"], "description": parameters["description"], "social_links": list(parameters["social_links"]), "vector_status": parameters["vector_status"]}
            self.clients[node["id"]] = node
            return [FakeRecord(c=dict(node))]
        if "SET c.vector_status" in cypher:
            node = self.clients.get(parameters["id"])
            if node is None:
                return []
            node["vector_status"] = parameters["vector_status"]
            return [FakeRecord(c=dict(node))]
        if "{email: $email}" in cypher:
            node = next((n for n in self.clients.values() if n["email"] == parameters["email"]), None)
            return [FakeRecord(c=dict(node))] if node else []
        if "HAS_DOCUMENT" in cypher:
            docs = [d for d in self.documents.values() if d["client_id"] == parameters["client_id"]]
            docs.sort(key=lambda d: d["created_at"], reverse=True)
            return [FakeRecord(d=dict(d)) for d in docs]
        if "MATCH (c:Client) RETURN c ORDER BY" in cypher:
            ordered = sorted(self.clients.values(), key=lambda c: (c["last_name"], c["first_name"]))
            return [FakeRecord(c=dict(c)) for c in ordered]
        if "MATCH (c:Client {id: $id})" in cypher:
            node = self.clients.get(parameters["id"])
            return [FakeRecord(c=dict(node))] if node else []
        return []


class FakeVectorStore:
    """Fake Pinecone store counting every call so reads can assert zero."""

    available = True

    def __init__(self):
        """Initialise call records."""
        self.embed_calls, self.upsert_calls, self.query_calls = [], [], []

    def verify_index(self):
        """Report the fake index as available."""
        return True

    def embed(self, text, input_type="passage"):
        """Record the embed and return a deterministic 1024-dimension vector."""
        self.embed_calls.append(text)
        return [0.1] * 1024

    def upsert(self, vector_id, vector, metadata):
        """Record any upsert."""
        self.upsert_calls.append((vector_id, list(vector), dict(metadata)))

    def query(self, vector, top_k, filter=None):
        """Record any query and return no matches."""
        self.query_calls.append((vector, top_k, filter))
        return []


class FakeLLM:
    """Fake Gemini client counting calls so reads can assert zero."""

    def __init__(self):
        """Initialise the call counter."""
        self.calls = 0

    def extract_document(self, *args, **kwargs):
        """Count an extraction call; reads must never reach this."""
        self.calls += 1
        raise RuntimeError("gemini must not be called by read endpoints")


@pytest.fixture()
def harness(monkeypatch):
    """Yield a test client backed by fakes seeded ACTIVE from the golden dataset."""
    monkeypatch.setenv("API_KEY", API_KEY)
    get_settings.cache_clear()
    driver, store, llm = FakeDriver(), FakeVectorStore(), FakeLLM()
    app = create_app(neo4j_driver=driver, vector_store=store, llm_client=llm)
    with TestClient(app) as client:
        yield client, app, driver, store, llm
    get_settings.cache_clear()


def assert_no_external(store, llm):
    """Assert zero Pinecone and Gemini calls were made."""
    assert store.embed_calls == [] and store.upsert_calls == [] and store.query_calls == [] and llm.calls == 0


def test_list_clients_sorted_golden(harness):
    """GET /clients returns all 5 golden clients sorted by last_name, first_name."""
    client, _app, _driver, store, llm = harness
    response = client.get("/clients", headers=AUTH)
    assert response.status_code == 200, response.text
    body = response.json()
    expected = sorted(CLIENTS, key=lambda c: (c["last_name"], c["first_name"]))
    assert len(body) == 5 and [item["id"] for item in body] == [c["id"] for c in expected]
    for item, golden in zip(body, expected):
        assert set(item) == CLIENT_KEYS and "embedding" not in item
        assert (item["first_name"], item["last_name"], item["email"], item["description"], item["social_links"]) == (golden["first_name"], golden["last_name"], golden["email"], golden["description"], golden["social_links"])
        assert item["vector_status"] == "ACTIVE"
    assert_no_external(store, llm)


def test_get_client_by_id_golden(harness):
    """GET /clients/{id} returns the golden client in the read shape."""
    client, _app, _driver, store, llm = harness
    golden = next(c for c in CLIENTS if c["id"] == JOHN_ID)
    response = client.get(f"/clients/{JOHN_ID}", headers=AUTH)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == CLIENT_KEYS and body["vector_status"] == "ACTIVE" and "embedding" not in body
    assert (body["first_name"], body["last_name"], body["email"]) == (golden["first_name"], golden["last_name"], golden["email"])
    assert_no_external(store, llm)


def test_get_client_unknown_404_gd_edge_009(harness):
    """gd-edge-009: GET /clients/{id} for an unknown id returns 404."""
    client, _app, _driver, store, llm = harness
    case = edge("gd-edge-009")
    response = client.get(f"/clients/{case['input']['id']}", headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    assert_no_external(store, llm)


def test_list_documents_newest_first_parsed_fields(harness):
    """GET documents for John returns his 2 golden documents newest first with parsed fields."""
    client, _app, _driver, store, llm = harness
    expected = sorted((d for d in DOCUMENTS if d["client_id"] == JOHN_ID), key=lambda d: d["created_at"], reverse=True)
    assert len(expected) == 2
    response = client.get(f"/clients/{JOHN_ID}/documents", headers=AUTH)
    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["id"] for item in body] == [d["id"] for d in expected]
    for item, golden in zip(body, expected):
        assert set(item) == DOC_KEYS
        assert "content" not in item and "sha256" not in item and "embedding" not in item
        assert item["extracted_fields"] == golden["extracted_fields"] and isinstance(item["extracted_fields"], dict)
        assert (item["client_id"], item["title"], item["type"], item["summary"], item["created_at"], item["vector_status"]) == (golden["client_id"], golden["title"], golden["type"], golden["summary"], golden["created_at"], "ACTIVE")
    assert_no_external(store, llm)


def test_list_documents_unknown_client_404_gd_edge_009(harness):
    """gd-edge-009: GET documents for an unknown client returns 404."""
    client, _app, _driver, store, llm = harness
    case = edge("gd-edge-009")
    response = client.get(f"/clients/{case['input']['id']}/documents", headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    assert_no_external(store, llm)


def test_pending_client_and_document_visible_on_reads(harness):
    """PENDING clients and documents are returned alike with vector_status PENDING."""
    client, _app, driver, store, llm = harness
    driver.clients[JOHN_ID]["vector_status"] = "PENDING"
    pending_doc = next(d for d in DOCUMENTS if d["client_id"] == JOHN_ID)
    driver.documents[pending_doc["id"]]["vector_status"] = "PENDING"
    single = client.get(f"/clients/{JOHN_ID}", headers=AUTH)
    assert single.status_code == 200 and single.json()["vector_status"] == "PENDING"
    listed = client.get("/clients", headers=AUTH)
    assert next(item for item in listed.json() if item["id"] == JOHN_ID)["vector_status"] == "PENDING"
    docs = client.get(f"/clients/{JOHN_ID}/documents", headers=AUTH)
    assert next(item for item in docs.json() if item["id"] == pending_doc["id"])["vector_status"] == "PENDING"
    assert_no_external(store, llm)


def test_read_endpoints_require_auth(harness):
    """Missing or wrong API keys return 401 on every read endpoint."""
    client, _app, _driver, store, llm = harness
    wrong = edge("gd-edge-011")["input"]["headers"]
    for path in ["/clients", f"/clients/{JOHN_ID}", f"/clients/{JOHN_ID}/documents"]:
        assert client.get(path).status_code == 401
        assert client.get(path, headers=wrong).status_code == 401
    assert_no_external(store, llm)


def test_post_clients_still_works_alongside_reads(harness):
    """POST /clients still creates a client after the GET routes are registered."""
    client, _app, _driver, store, llm = harness
    payload = {"first_name": "New", "last_name": "Person", "email": "new.person@example.com", "description": "x", "social_links": []}
    response = client.post("/clients", json=payload, headers=AUTH)
    assert response.status_code == 201, response.text
    assert response.json()["email"] == payload["email"] and "embedding" not in response.json()
    assert len(store.embed_calls) == 1 and len(store.upsert_calls) == 1 and llm.calls == 0

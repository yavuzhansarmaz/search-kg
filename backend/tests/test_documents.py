"""Document endpoint tests with fake Neo4j, Pinecone, and Gemini, loaded from the golden dataset."""

import hashlib
import json
import uuid
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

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
    """In-memory fake Neo4j driver storing Client and Document nodes."""

    def __init__(self, order=None):
        """Initialise empty stores, a shared call-order log, and failure flags."""
        self.clients = {}
        self.documents = {}
        self.calls = []
        self.order = order if order is not None else []
        self.fail_create_document = False
        self.fail_document_status = False

    def session(self):
        """Return a fake session."""
        return FakeSession(self)

    def close(self):
        """Close the fake driver."""

    def handle(self, cypher, parameters):
        """Answer client and document repository Cypher from the node stores."""
        self.calls.append((cypher, parameters))
        if cypher.startswith(("CREATE CONSTRAINT", "CREATE INDEX")):
            return []
        if "RETURN 1" in cypher:
            return [FakeRecord(value=1)]
        if "CREATE (d:Document" in cypher:
            self.order.append("neo4j_create_document")
            if self.fail_create_document:
                raise RuntimeError("neo4j down")
            if parameters["client_id"] not in self.clients:
                return []
            node = {"id": parameters["id"], "client_id": parameters["client_id"], "title": parameters["title"], "content": parameters["content"], "sha256": parameters["sha256"], "type": parameters["type"], "extracted_fields_json": parameters["extracted_fields_json"], "summary": parameters["summary"], "vector_status": parameters["vector_status"], "created_at": parameters["created_at"]}
            self.documents[node["id"]] = node
            return [FakeRecord(d=dict(node))]
        if "CREATE (c:Client" in cypher:
            node = {"id": parameters["id"], "first_name": parameters["first_name"], "last_name": parameters["last_name"], "email": parameters["email"], "description": parameters["description"], "social_links": list(parameters["social_links"]), "vector_status": parameters["vector_status"]}
            self.clients[node["id"]] = node
            return [FakeRecord(c=dict(node))]
        if "{client_id: $client_id, sha256: $sha256}" in cypher:
            node = next((n for n in self.documents.values() if n["client_id"] == parameters["client_id"] and n["sha256"] == parameters["sha256"]), None)
            return [FakeRecord(d=dict(node))] if node else []
        if "SET d.vector_status" in cypher:
            self.order.append("neo4j_mark_active")
            if self.fail_document_status:
                raise RuntimeError("neo4j down")
            node = self.documents.get(parameters["id"])
            if node is None:
                return []
            node["vector_status"] = parameters["vector_status"]
            return [FakeRecord(d=dict(node))]
        if "SET c.vector_status" in cypher:
            node = self.clients.get(parameters["id"])
            if node is None:
                return []
            node["vector_status"] = parameters["vector_status"]
            return [FakeRecord(c=dict(node))]
        if "MATCH (d:Document {id: $id})" in cypher:
            node = self.documents.get(parameters["id"])
            return [FakeRecord(d=dict(node))] if node else []
        if "{email: $email}" in cypher:
            node = next((n for n in self.clients.values() if n["email"] == parameters["email"]), None)
            return [FakeRecord(c=dict(node))] if node else []
        if "MATCH (c:Client {id: $id})" in cypher or "{id: $id}" in cypher:
            node = self.clients.get(parameters.get("id")) or self.clients.get(parameters.get("client_id"))
            return [FakeRecord(c=dict(node))] if node else []
        return []


class FakeVectorStore:
    """Fake Pinecone store recording embed, query, and upsert calls in a shared order log."""

    available = True

    def __init__(self, order=None):
        """Initialise call records, canned query results, and failure flags."""
        self.order = order if order is not None else []
        self.embed_calls = []
        self.upsert_calls = []
        self.query_calls = []
        self.query_results = []
        self.fail_embed = False
        self.fail_query = False
        self.fail_upsert_times = 0

    def verify_index(self):
        """Report the fake index as available."""
        return True

    def embed(self, text, input_type="passage"):
        """Record the text and return a deterministic 1024-dimension vector."""
        self.order.append("embed")
        self.embed_calls.append(text)
        if self.fail_embed:
            raise RuntimeError("pinecone embed down")
        return [0.1] * 1024

    def upsert(self, vector_id, vector, metadata):
        """Record the upsert, failing while fail_upsert_times remains."""
        self.order.append("upsert")
        self.upsert_calls.append((vector_id, list(vector), dict(metadata)))
        if self.fail_upsert_times > 0:
            self.fail_upsert_times -= 1
            raise RuntimeError("pinecone upsert down")

    def query(self, vector, top_k, filter=None):
        """Record the query and return the canned matches."""
        self.order.append("query")
        self.query_calls.append((vector, top_k, filter))
        if self.fail_query:
            raise RuntimeError("pinecone query down")
        return list(self.query_results)


class FakeLLM:
    """Fake Gemini client returning queued outputs and recording calls in a shared order log."""

    def __init__(self, order=None):
        """Initialise the output queue, call records, and failure flag."""
        self.order = order if order is not None else []
        self.outputs = []
        self.calls = []
        self.fail = False

    def extract_document(self, title, content, correction_errors=None):
        """Record the call and return the next queued output."""
        self.order.append("gemini")
        self.calls.append((title, content, correction_errors))
        if self.fail:
            raise RuntimeError("gemini down")
        if not self.outputs:
            raise RuntimeError("no fake llm output queued")
        return self.outputs.pop(0)


@pytest.fixture()
def harness(monkeypatch):
    """Yield a test client backed by fakes with all golden clients seeded ACTIVE."""
    monkeypatch.setenv("API_KEY", API_KEY)
    get_settings.cache_clear()
    order = []
    driver, store, llm = FakeDriver(order), FakeVectorStore(order), FakeLLM(order)
    for golden in load_golden("clients.json")["clients"]:
        driver.clients[golden["id"]] = {"id": golden["id"], "first_name": golden["first_name"], "last_name": golden["last_name"], "email": golden["email"], "description": golden["description"], "social_links": list(golden["social_links"]), "vector_status": "ACTIVE"}
    app = create_app(neo4j_driver=driver, vector_store=store, llm_client=llm)
    with TestClient(app) as client:
        yield client, app, driver, store, llm, order
    get_settings.cache_clear()


def seed_document(driver, golden, status="ACTIVE"):
    """Store one golden document directly in the fake driver."""
    node = {"id": golden["id"], "client_id": golden["client_id"], "title": golden["title"], "content": golden["content"], "sha256": golden["sha256"], "type": golden["type"], "extracted_fields_json": json.dumps(golden["extracted_fields"]), "summary": golden["summary"], "vector_status": status, "created_at": golden["created_at"]}
    driver.documents[node["id"]] = node
    return node


def golden_document(document_id):
    """Return one golden document by id."""
    return next(doc for doc in load_golden("documents.json")["documents"] if doc["id"] == document_id)


def extraction_of(golden):
    """Build the Gemini output matching one golden document."""
    return {"type": golden["type"], "extracted_fields": dict(golden["extracted_fields"]), "summary": golden["summary"]}


def edge(case_id):
    """Return one golden edge case by id."""
    return next(case for case in load_golden("edge_cases.json")["cases"] if case["id"] == case_id)


def test_all_golden_documents_create_201_shape_sha_embedding_metadata(harness):
    """All 8 golden documents create with exact SHA, embedding text, metadata, and pipeline order."""
    client, _app, driver, store, llm, order = harness
    required = set(load_golden("schemas.json")["schemas"]["Document"]["required"])
    for golden in load_golden("documents.json")["documents"]:
        llm.outputs = [extraction_of(golden)]
        embed_before, order_before = len(store.embed_calls), len(order)
        response = client.post(f"/clients/{golden['client_id']}/documents", json={"title": golden["title"], "content": golden["content"]}, headers=AUTH)
        assert response.status_code == 201, response.text
        body = response.json()
        assert set(body) == required
        assert "sha256" not in body and "embedding" not in body
        assert uuid.UUID(body["id"]) and body["client_id"] == golden["client_id"]
        assert body["type"] == golden["type"] and body["extracted_fields"] == golden["extracted_fields"]
        assert body["summary"] == golden["summary"] and body["duplicate"] is False
        datetime.fromisoformat(body["created_at"].replace("Z", "+00:00"))
        assert hashlib.sha256(golden["_normalized_content_for_sha"].encode()).hexdigest() == golden["sha256"]
        stored = driver.documents[body["id"]]
        assert stored["sha256"] == golden["sha256"] and stored["vector_status"] == "ACTIVE"
        assert stored["content"] == golden["content"] and "embedding" not in stored
        assert json.loads(stored["extracted_fields_json"]) == golden["extracted_fields"]
        new_embeds = store.embed_calls[embed_before:]
        assert new_embeds[0] == golden["content"]
        assert new_embeds[-1] == golden["_expected_embedding_text"]
        _vid, _vec, metadata = store.upsert_calls[-1]
        assert _vid == body["id"] and metadata == golden["_expected_pinecone_metadata"]
        assert order[order_before:] == ["embed", "query", "gemini", "embed", "neo4j_create_document", "upsert", "neo4j_mark_active"]


def test_trimming_stores_outer_trimmed_original_case(harness):
    """Padded title and content are stored trimmed with original case preserved."""
    client, _app, driver, _store, llm, _order = harness
    golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    llm.outputs = [extraction_of(golden)]
    response = client.post(f"/clients/{golden['client_id']}/documents", json={"title": f"  {golden['title']}  ", "content": f"\n  {golden['content']}  "}, headers=AUTH)
    assert response.status_code == 201
    assert response.json()["title"] == golden["title"] and response.json()["content"] == golden["content"]


def test_gd_edge_003_unknown_client_404_before_any_work(harness):
    """gd-edge-003: an unknown client returns 404 before dedup, Gemini, or embedding."""
    client, _app, driver, store, llm, _order = harness
    case = edge("gd-edge-003")
    response = client.post(f"/clients/{case['input']['client_id']}/documents", json={"title": case["input"]["title"], "content": case["input"]["content"]}, headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    assert store.embed_calls == [] and store.query_calls == [] and llm.calls == [] and driver.documents == {}


def test_gd_edge_005_overlong_content_422_never_truncated(harness):
    """gd-edge-005: 8001-character content returns 422 and writes nothing."""
    client, _app, driver, store, llm, _order = harness
    case = edge("gd-edge-005")
    content = "x" * 8001
    response = client.post(f"/clients/{case['input']['client_id']}/documents", json={"title": case["input"]["title"], "content": content}, headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    assert driver.documents == {} and store.embed_calls == [] and llm.calls == []


def test_gd_edge_008_whitespace_title_422(harness):
    """gd-edge-008: a whitespace-only title returns 422 and writes nothing."""
    client, _app, driver, _store, _llm, _order = harness
    case = edge("gd-edge-008")
    response = client.post(f"/clients/{case['input']['client_id']}/documents", json={"title": case["input"]["title"], "content": case["input"]["content"]}, headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    assert driver.documents == {}


def test_empty_content_422(harness):
    """Whitespace-only content returns 422."""
    client, _app, driver, _store, _llm, _order = harness
    golden = load_golden("clients.json")["clients"][0]
    response = client.post(f"/clients/{golden['id']}/documents", json={"title": "T", "content": "   "}, headers=AUTH)
    assert response.status_code == 422 and driver.documents == {}


def test_documents_endpoint_requires_auth(harness):
    """Missing or wrong API keys return 401 on the documents endpoint."""
    client, _app, _driver, _store, _llm, _order = harness
    url = f"/clients/{load_golden('clients.json')['clients'][0]['id']}/documents"
    assert client.post(url, json={"title": "T", "content": "hello"}).status_code == edge("gd-edge-010")["expected"]["status"]
    assert client.post(url, json={"title": "T", "content": "hello"}, headers=edge("gd-edge-011")["input"]["headers"]).status_code == 401


def test_neo4j_step1_failure_503_no_upsert(harness):
    """A Neo4j failure at persistence step 1 returns 503 with no Pinecone upsert."""
    client, _app, driver, store, llm, _order = harness
    golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    llm.outputs = [extraction_of(golden)]
    driver.fail_create_document = True
    response = client.post(f"/clients/{golden['client_id']}/documents", json={"title": golden["title"], "content": golden["content"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "database unavailable"}
    assert store.upsert_calls == [] and driver.documents == {}


def test_pinecone_step2_failure_503_pending_after_three_upsert_attempts(harness):
    """A Pinecone failure at step 2 retries 3 times, returns 503, and leaves the node PENDING."""
    client, _app, driver, store, llm, _order = harness
    golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    llm.outputs = [extraction_of(golden)]
    store.fail_upsert_times = 99
    response = client.post(f"/clients/{golden['client_id']}/documents", json={"title": golden["title"], "content": golden["content"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "vector store unavailable"}
    assert len(store.upsert_calls) == 3 and len({call[0] for call in store.upsert_calls}) == 1
    assert len(driver.documents) == 1 and next(iter(driver.documents.values()))["vector_status"] == "PENDING"


def test_pinecone_transient_failure_recovers_within_retry(harness):
    """One transient upsert failure is retried and the create still returns 201 ACTIVE."""
    client, _app, driver, store, llm, _order = harness
    golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    llm.outputs = [extraction_of(golden)]
    store.fail_upsert_times = 1
    response = client.post(f"/clients/{golden['client_id']}/documents", json={"title": golden["title"], "content": golden["content"]}, headers=AUTH)
    assert response.status_code == 201 and len(store.upsert_calls) == 2
    assert next(iter(driver.documents.values()))["vector_status"] == "ACTIVE"


def test_neo4j_step3_failure_503_pending(harness):
    """A Neo4j failure at step 3 returns 503 naming the database and leaves the node PENDING."""
    client, _app, driver, store, llm, _order = harness
    golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    llm.outputs = [extraction_of(golden)]
    driver.fail_document_status = True
    response = client.post(f"/clients/{golden['client_id']}/documents", json={"title": golden["title"], "content": golden["content"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "database unavailable"}
    assert len(store.upsert_calls) == 1
    assert next(iter(driver.documents.values()))["vector_status"] == "PENDING"


def test_gemini_service_failure_503_no_persistence(harness):
    """A Gemini outage returns 503 naming the llm service with no persistence."""
    client, _app, driver, store, llm, _order = harness
    golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    llm.fail = True
    response = client.post(f"/clients/{golden['client_id']}/documents", json={"title": golden["title"], "content": golden["content"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "llm service unavailable"}
    assert driver.documents == {} and store.upsert_calls == []


def test_embedding_service_failure_503_no_persistence(harness):
    """A Pinecone embedding outage returns 503 naming the embedding service with no persistence."""
    client, _app, driver, store, llm, _order = harness
    golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    store.fail_embed = True
    response = client.post(f"/clients/{golden['client_id']}/documents", json={"title": golden["title"], "content": golden["content"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "embedding service unavailable"}
    assert driver.documents == {} and llm.calls == [] and store.upsert_calls == []


def test_vector_store_unavailable_flag_503_without_calls(harness):
    """The startup unavailable flag returns 503 vector store unavailable before the dedup embed."""
    client, app, driver, store, llm, _order = harness
    app.state.vector_store_available = False
    golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    response = client.post(f"/clients/{golden['client_id']}/documents", json={"title": golden["title"], "content": golden["content"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "vector store unavailable"}
    assert store.embed_calls == [] and llm.calls == [] and driver.documents == {}


def test_gemini_client_behind_fake_sdk():
    """The real Gemini client sends the response JSON schema and parses JSON text."""
    from app.clients.gemini_client import RESPONSE_JSON_SCHEMA, GeminiClient

    calls = {}

    class FakeModels:
        """Fake Gemini models endpoint."""

        def generate_content(self, model, contents, config):
            """Record the call and return JSON text."""
            calls["model"], calls["contents"], calls["config"] = model, contents, config
            return type("R", (), {"text": '{"type": "other", "extracted_fields": {}, "summary": "S."}', "parsed": None})()

    class FakeSdk:
        """Fake Gemini SDK client."""

        models = FakeModels()

    gemini = GeminiClient(api_key="k", model="test-model", genai_factory=lambda **kw: FakeSdk())
    result = gemini.extract_document("T", "body")
    assert result == {"type": "other", "extracted_fields": {}, "summary": "S."}
    assert calls["model"] == "test-model" and "body" in calls["contents"]
    schema = getattr(calls["config"], "response_json_schema", None) or calls["config"]["response_json_schema"]
    assert schema == RESPONSE_JSON_SCHEMA
    assert schema["properties"]["type"]["enum"] == ["utility_bill", "identity_doc", "address_proof", "income_proof", "other"]

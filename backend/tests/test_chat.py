"""Chat endpoint tests with fake Neo4j, Pinecone, and Gemini, loaded from the golden dataset."""

import json

import pytest
from fastapi.testclient import TestClient

from app.clients.gemini_client import GeminiClient
from app.main import create_app
from app.settings import get_settings
from tests.conftest import load_golden

API_KEY = "test-api-key"
AUTH = {"X-API-Key": API_KEY}
CLIENT_KEYS = {"kind", "id", "score", "first_name", "last_name", "email", "description", "social_links"}
DOCUMENT_KEYS = {"kind", "id", "score", "client_id", "client_name", "title", "type", "summary", "created_at"}
CHAT_CASES = load_golden("chat_cases.json")["cases"]
CLIENTS = {item["id"]: item for item in load_golden("clients.json")["clients"]}
DOCUMENTS = {item["id"]: item for item in load_golden("documents.json")["documents"]}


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
        """Initialise node stores seeded from the golden dataset and a failure flag."""
        self.clients = {c["id"]: {"id": c["id"], "first_name": c["first_name"], "last_name": c["last_name"], "email": c["email"], "description": c["description"], "social_links": list(c["social_links"]), "vector_status": "ACTIVE"} for c in CLIENTS.values()}
        self.documents = {d["id"]: {"id": d["id"], "client_id": d["client_id"], "title": d["title"], "content": d["content"], "sha256": d["sha256"], "type": d["type"], "extracted_fields_json": json.dumps(d["extracted_fields"]), "summary": d["summary"], "vector_status": d.get("vector_status", "ACTIVE"), "created_at": d["created_at"]} for d in DOCUMENTS.values()}
        self.fail = False

    def session(self):
        """Return a fake session."""
        return FakeSession(self)

    def close(self):
        """Close the fake driver."""

    def handle(self, cypher, parameters):
        """Answer client-by-id and document-by-id Cypher from the node stores."""
        if self.fail:
            raise RuntimeError("neo4j down")
        if "MATCH (c:Client {id: $id})" in cypher:
            node = self.clients.get(parameters["id"])
            return [FakeRecord(c=dict(node))] if node else []
        if "MATCH (d:Document {id: $id})" in cypher:
            node = self.documents.get(parameters["id"])
            return [FakeRecord(d=dict(node))] if node else []
        return []


class FakeVectorStore:
    """Fake Pinecone store whose query results are keyed to the last embedded question."""

    available = True

    def __init__(self):
        """Initialise results derived from golden chat cases and call records."""
        self.results_by_query = {case["question"]: [{"id": item_id, "score": 0.99 - 0.01 * index, "metadata": {"kind": "bogus", "title": "WRONG"}} for index, item_id in enumerate(case.get("expected_source_ids", []))] for case in CHAT_CASES}
        self.custom_results = None
        self.last_text = None
        self.embed_calls = []
        self.query_calls = []
        self.upsert_calls = []
        self.fail_embed = False
        self.fail_query = False

    def verify_index(self):
        """Report the fake index as available."""
        return True

    def embed(self, text, input_type="passage"):
        """Record the text and return a deterministic 1024-dimension vector."""
        self.embed_calls.append(text)
        self.last_text = text
        if self.fail_embed:
            raise RuntimeError("pinecone embed down")
        return [0.1] * 1024

    def upsert(self, vector_id, vector, metadata):
        """Record any upsert so tests can assert chat never writes."""
        self.upsert_calls.append((vector_id, list(vector), dict(metadata)))

    def query(self, vector, top_k, filter=None):
        """Record the query and return matches for the last embedded text."""
        self.query_calls.append((vector, top_k, filter))
        if self.fail_query:
            raise RuntimeError("pinecone query down")
        if self.custom_results is not None:
            return list(self.custom_results)
        return list(self.results_by_query.get(self.last_text, []))


class FakeLLM:
    """Fake Gemini client returning an answer built from the supplied context."""

    def __init__(self):
        """Initialise call records and a failure flag."""
        self.calls = []
        self.extract_calls = 0
        self.fail_answer = False

    def extract_document(self, *args, **kwargs):
        """Count an extraction call; chat must never use extraction."""
        self.extract_calls += 1
        raise RuntimeError("gemini extraction must not be called by chat")

    def answer_question(self, question, context):
        """Record the call and answer from the context text."""
        self.calls.append((question, context))
        if self.fail_answer:
            raise RuntimeError("gemini down")
        return f"Answer based only on context: {context}"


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


def edge(case_id):
    """Return one golden edge case by id."""
    return next(case for case in load_golden("edge_cases.json")["cases"] if case["id"] == case_id)


def case(case_id):
    """Return one golden chat case by id."""
    return next(item for item in CHAT_CASES if item["id"] == case_id)


@pytest.mark.parametrize("case_id", ["gd-chat-001", "gd-chat-002", "gd-chat-003"])
def test_golden_chat_cases(harness, case_id):
    """gd-chat-001..003 return answers with the golden sources in the section 6 shape."""
    client, _app, _driver, store, llm = harness
    golden = case(case_id)
    response = client.post("/chat", json={"question": golden["question"]}, headers=AUTH)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"answer", "sources"} and body["answer"]
    source_ids = [item["id"] for item in body["sources"]]
    for expected_id in golden["expected_source_ids"]:
        assert expected_id in source_ids
    if golden.get("expected_answer_contains_any"):
        assert any(text in body["answer"] for text in golden["expected_answer_contains_any"])
    for item in body["sources"]:
        assert "content" not in item and "embedding" not in item and "sha256" not in item and "duplicate" not in item and "vector_status" not in item and "extracted_fields" not in item
        if item["id"] in CLIENTS:
            golden_client = CLIENTS[item["id"]]
            assert set(item) == CLIENT_KEYS and item["kind"] == "client"
            assert (item["first_name"], item["last_name"], item["email"]) == (golden_client["first_name"], golden_client["last_name"], golden_client["email"])
        else:
            golden_doc = DOCUMENTS[item["id"]]
            assert set(item) == DOCUMENT_KEYS and item["kind"] == "document"
            owner = CLIENTS[golden_doc["client_id"]]
            assert (item["client_id"], item["client_name"], item["title"], item["type"], item["summary"], item["created_at"]) == (golden_doc["client_id"], f"{owner['first_name']} {owner['last_name']}", golden_doc["title"], golden_doc["type"], golden_doc["summary"], golden_doc["created_at"])
    assert store.embed_calls == [golden["question"]] and len(store.query_calls) == 1 and store.upsert_calls == []
    _vector, top_k, query_filter = store.query_calls[0]
    assert top_k == 20 and query_filter is None and llm.extract_calls == 0 and len(llm.calls) == 1
    asked, context = llm.calls[0]
    assert asked == golden["question"] and golden["expected_source_ids"][0] in context and "score" in context


def test_gd_chat_001_context_includes_extracted_fields(harness):
    """The Gemini context for gd-chat-001 includes extracted fields not present in sources."""
    client, _app, _driver, _store, llm = harness
    golden = case("gd-chat-001")
    response = client.post("/chat", json={"question": golden["question"]}, headers=AUTH)
    assert response.status_code == 200
    _asked, context = llm.calls[0]
    assert "British Gas" in context and "12 Baker Street" in context and "utility_bill" in context


def test_gd_chat_004_no_results_fixed_answer_without_gemini(harness):
    """gd-chat-004 returns the exact fixed answer with no Gemini call."""
    client, _app, _driver, store, llm = harness
    golden = case("gd-chat-004")
    store.custom_results = []
    response = client.post("/chat", json={"question": golden["question"]}, headers=AUTH)
    assert response.status_code == 200
    assert response.json() == {key: golden["expected"][key] for key in ("answer", "sources")}
    assert golden["expected"]["gemini_called"] is False and llm.calls == [] and llm.extract_calls == 0
    assert len(store.query_calls) == 1


def test_gd_edge_012_whitespace_question_422(harness):
    """gd-edge-012: a whitespace-only question returns 422 with no external calls."""
    client, _app, _driver, store, llm = harness
    golden = edge("gd-edge-012")
    response = client.post("/chat", json=golden["input"], headers=AUTH)
    assert response.status_code == golden["expected"]["status"]
    assert store.embed_calls == [] and store.query_calls == [] and llm.calls == []


@pytest.mark.parametrize("payload", [{}, {"question": ""}, {"question": None}])
def test_empty_or_missing_question_422(harness, payload):
    """Empty or missing questions return 422 with no external calls."""
    client, _app, _driver, store, llm = harness
    assert client.post("/chat", json=payload, headers=AUTH).status_code == 422
    assert store.embed_calls == [] and store.query_calls == [] and llm.calls == []


def test_chat_requires_auth_minimal(harness):
    """Missing or wrong API keys return 401 on /chat."""
    client, _app, _driver, _store, _llm = harness
    payload = {"question": case("gd-chat-001")["question"]}
    assert client.post("/chat", json=payload).status_code == edge("gd-edge-010")["expected"]["status"]
    assert client.post("/chat", json=payload, headers=edge("gd-edge-011")["input"]["headers"]).status_code == 401


def test_padded_question_is_trimmed_before_embedding(harness):
    """A padded question is embedded and answered in trimmed form."""
    client, _app, _driver, store, llm = harness
    golden = case("gd-chat-001")
    response = client.post("/chat", json={"question": f"  {golden['question']}  "}, headers=AUTH)
    assert response.status_code == 200 and store.embed_calls == [golden["question"]]
    assert llm.calls[0][0] == golden["question"]


def test_chat_never_returns_pending_sources(harness):
    """A PENDING hit is dropped from sources and never reaches the Gemini context."""
    client, _app, driver, store, llm = harness
    golden = case("gd-chat-003")
    pending_id, active_id = golden["expected_source_ids"]
    driver.documents[pending_id]["vector_status"] = "PENDING"
    store.custom_results = [{"id": pending_id, "score": 0.99, "metadata": {}}, {"id": active_id, "score": 0.98, "metadata": {}}]
    response = client.post("/chat", json={"question": golden["question"]}, headers=AUTH)
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["sources"]] == [active_id]
    assert pending_id not in llm.calls[0][1]


def test_embedding_failure_503_names_embedding_service(harness):
    """A Pinecone embedding failure returns 503 naming the embedding service."""
    client, _app, _driver, store, llm = harness
    store.fail_embed = True
    response = client.post("/chat", json={"question": case("gd-chat-001")["question"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "embedding service unavailable"}
    assert store.query_calls == [] and llm.calls == []


def test_query_failure_503_names_vector_store(harness):
    """A Pinecone query failure returns 503 naming the vector store."""
    client, _app, _driver, store, llm = harness
    store.fail_query = True
    response = client.post("/chat", json={"question": case("gd-chat-001")["question"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "vector store unavailable"}
    assert llm.calls == []


def test_neo4j_failure_503_names_database(harness):
    """A Neo4j hydration failure returns 503 naming the database."""
    client, _app, driver, _store, llm = harness
    driver.fail = True
    response = client.post("/chat", json={"question": case("gd-chat-001")["question"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "database unavailable"}
    assert llm.calls == []


def test_gemini_failure_503_names_llm_service(harness):
    """A Gemini answer failure returns 503 naming the llm service."""
    client, _app, _driver, _store, llm = harness
    llm.fail_answer = True
    response = client.post("/chat", json={"question": case("gd-chat-001")["question"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "llm service unavailable"}


def test_unavailable_vector_store_flag_503_without_calls(harness):
    """The startup unavailable flag returns 503 vector store unavailable before embedding."""
    client, app, _driver, store, llm = harness
    app.state.vector_store_available = False
    response = client.post("/chat", json={"question": case("gd-chat-001")["question"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "vector store unavailable"}
    assert store.embed_calls == [] and store.query_calls == [] and llm.calls == []


def test_gemini_answer_method_is_separate_from_extraction():
    """GeminiClient.answer_question calls generate_content once without the extraction schema."""
    calls = []

    class FakeModels:
        """Fake Gemini models surface returning fixed text."""

        def generate_content(self, **kwargs):
            """Record the call and return a fixed answer."""
            calls.append(kwargs)
            return type("Response", (), {"text": "  Grounded answer.  "})()

    fake_client = type("Client", (), {"models": FakeModels()})()
    gemini = GeminiClient(api_key="key", model="model", genai_factory=lambda api_key: fake_client)
    assert gemini.answer_question("Who?", "kind: client") == "Grounded answer."
    assert len(calls) == 1 and calls[0]["model"] == "model" and "config" not in calls[0]
    assert "only the context" in calls[0]["contents"] and "kind: client" in calls[0]["contents"]

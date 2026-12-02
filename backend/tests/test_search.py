"""Search endpoint tests with fake Neo4j, Pinecone, and Gemini, loaded from the golden dataset."""

import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import get_settings
from tests.conftest import load_golden

API_KEY = "test-api-key"
AUTH = {"X-API-Key": API_KEY}
CLIENT_KEYS = {"kind", "id", "score", "first_name", "last_name", "email", "description", "social_links"}
DOCUMENT_KEYS = {"kind", "id", "score", "client_id", "client_name", "title", "type", "summary", "created_at"}
SEARCH_CASES = load_golden("search_cases.json")["cases"]
CLIENTS = {item["id"]: item for item in load_golden("clients.json")["clients"]}
DOCUMENTS = {item["id"]: item for item in load_golden("documents.json")["documents"]}


def expected_ids(case):
    """Derive the expected ordered ids for one golden search case."""
    if case.get("expected_ids"):
        return list(case["expected_ids"])
    return [case["expected_top"]["id"]]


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
    """Fake Pinecone store whose query results are keyed to the last embedded query text."""

    available = True

    def __init__(self):
        """Initialise results derived from golden search cases and call records."""
        self.results_by_query = {case["query"]: [{"id": item_id, "score": 0.99 - 0.01 * index, "metadata": {"kind": "bogus", "first_name": "WRONG", "title": "WRONG", "email": "wrong@example.com"}} for index, item_id in enumerate(expected_ids(case))] for case in SEARCH_CASES}
        self.custom_results = None
        self.last_text = None
        self.embed_calls = []
        self.embed_input_types = []
        self.query_calls = []
        self.upsert_calls = []
        self.fail_embed = False
        self.fail_query = False

    def verify_index(self):
        """Report the fake index as available."""
        return True

    def embed(self, text, input_type="passage"):
        """Record the text and input_type and return a deterministic 1024-dimension vector."""
        self.embed_calls.append(text)
        self.embed_input_types.append(input_type)
        self.last_text = text
        if self.fail_embed:
            raise RuntimeError("pinecone embed down")
        return [0.1] * 1024

    def upsert(self, vector_id, vector, metadata):
        """Record any upsert so tests can assert search never writes."""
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
    """Fake Gemini client counting calls so tests can assert search makes none."""

    def __init__(self):
        """Initialise the call counter."""
        self.calls = 0

    def extract_document(self, *args, **kwargs):
        """Count an extraction call; search must never reach this."""
        self.calls += 1
        raise RuntimeError("gemini must not be called by search")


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


@pytest.mark.parametrize("case", SEARCH_CASES, ids=[case["id"] for case in SEARCH_CASES])
def test_golden_search_cases(harness, case):
    """Each gd-search-* case returns its golden ids in order with Neo4j-only display fields."""
    client, _app, _driver, store, llm = harness
    response = client.get("/search", params={"q": case["query"]}, headers=AUTH)
    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["id"] for item in body] == expected_ids(case)
    if case.get("expected_top"):
        assert body[0]["kind"] == case["expected_top"]["kind"] and body[0]["id"] == case["expected_top"]["id"]
    if case.get("expected_top_any"):
        assert body[0]["id"] in case["expected_top_any"]
    if case.get("must_include"):
        assert case["must_include"] in [item["id"] for item in body]
    assert [item["score"] for item in body] == sorted((item["score"] for item in body), reverse=True)
    for item in body:
        assert "content" not in item and "embedding" not in item and "sha256" not in item and "duplicate" not in item and "vector_status" not in item
        if item["id"] in CLIENTS:
            golden = CLIENTS[item["id"]]
            assert set(item) == CLIENT_KEYS and item["kind"] == "client"
            assert (item["first_name"], item["last_name"], item["email"], item["description"], item["social_links"]) == (golden["first_name"], golden["last_name"], golden["email"], golden["description"], golden["social_links"])
        else:
            golden = DOCUMENTS[item["id"]]
            assert set(item) == DOCUMENT_KEYS and item["kind"] == "document"
            owner = CLIENTS[golden["client_id"]]
            assert (item["client_id"], item["client_name"], item["title"], item["type"], item["summary"], item["created_at"]) == (golden["client_id"], f"{owner['first_name']} {owner['last_name']}", golden["title"], golden["type"], golden["summary"], golden["created_at"])
    assert store.embed_calls == [case["query"]] and len(store.query_calls) == 1
    _vector, top_k, query_filter = store.query_calls[0]
    assert top_k == 20 and query_filter is None and store.upsert_calls == [] and llm.calls == 0


@pytest.mark.parametrize("case_id", ["gd-edge-001", "gd-edge-002"])
def test_edge_empty_or_whitespace_query_422(harness, case_id):
    """gd-edge-001/002: empty or whitespace q returns 422 with no external calls."""
    client, _app, _driver, store, llm = harness
    case = edge(case_id)
    response = client.get("/search", params={"q": case["input"]["q"]}, headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    assert store.embed_calls == [] and store.query_calls == [] and llm.calls == 0


def test_missing_query_422(harness):
    """A missing q parameter returns 422."""
    client, _app, _driver, store, _llm = harness
    assert client.get("/search", headers=AUTH).status_code == 422
    assert store.embed_calls == [] and store.query_calls == []


def test_search_requires_auth(harness):
    """Missing or wrong API keys return 401 on /search per gd-edge-010/011."""
    client, _app, _driver, _store, _llm = harness
    query = SEARCH_CASES[0]["query"]
    assert client.get("/search", params={"q": query}).status_code == edge("gd-edge-010")["expected"]["status"]
    assert client.get("/search", params={"q": query}, headers=edge("gd-edge-011")["input"]["headers"]).status_code == 401


def test_padded_query_is_trimmed_before_embedding(harness):
    """A padded query is embedded in trimmed form and still matches."""
    client, _app, _driver, store, _llm = harness
    case = SEARCH_CASES[0]
    response = client.get("/search", params={"q": f"  {case['query']}  "}, headers=AUTH)
    assert response.status_code == 200 and store.embed_calls == [case["query"]]
    assert [item["id"] for item in response.json()] == expected_ids(case)


def test_search_embeds_query_with_query_input_type(harness):
    """Regression: llama-text-embed-v2 is asymmetric — a search query embedded
    as "passage" ranks short client texts above the matching documents
    (live: "address proof" returned clients 0.31-0.44 over utility bills).
    Search/chat queries must embed with input_type="query"; stored
    client/document texts keep input_type="passage"."""
    client, _app, _driver, store, _llm = harness
    response = client.get("/search", params={"q": "address proof"}, headers=AUTH)
    assert response.status_code == 200
    assert store.embed_input_types == ["query"]


def test_owner_bonus_ranks_strong_owner_match_documents_first(harness):
    """Graph rerank: a document whose owner client matches the same query is
    boosted by cosine * (1 + 0.5 * owner_cosine), so "John Doe address
    proof Nevis Wealth" returns his utility bill above the client record
    itself, while a document whose owner did not match is not boosted."""
    client, _app, _driver, store, _llm = harness
    owner = CLIENTS["11111111-1111-4111-8111-111111111111"]
    owned_doc = DOCUMENTS["aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"]
    other_doc = DOCUMENTS["ffffffff-ffff-4fff-8fff-ffffffffffff"]
    store.custom_results = [
        {"id": owner["id"], "score": 0.90, "metadata": {}},
        {"id": other_doc["id"], "score": 0.85, "metadata": {}},
        {"id": owned_doc["id"], "score": 0.80, "metadata": {}},
    ]
    response = client.get("/search", params={"q": "John Doe address proof WealthPlatform"}, headers=AUTH)
    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body] == [owned_doc["id"], owner["id"], other_doc["id"]]
    assert body[0]["score"] == pytest.approx(0.80 * (1 + 0.5 * 0.90))
    assert body[2]["score"] == pytest.approx(0.85)


def test_empty_index_returns_200_empty_list(harness):
    """No Pinecone matches returns 200 with an empty array."""
    client, _app, _driver, store, llm = harness
    store.custom_results = []
    response = client.get("/search", params={"q": SEARCH_CASES[0]["query"]}, headers=AUTH)
    assert response.status_code == 200 and response.json() == []
    assert len(store.query_calls) == 1 and llm.calls == 0


def test_hydration_drops_pending_and_orphans_and_fills_to_ten(harness):
    """PENDING records and orphan vectors are dropped and the top 10 fills from later hits."""
    client, _app, driver, store, _llm = harness
    pending_client = next(iter(CLIENTS.values()))
    pending_document = next(iter(DOCUMENTS.values()))
    driver.clients[pending_client["id"]]["vector_status"] = "PENDING"
    driver.documents[pending_document["id"]]["vector_status"] = "PENDING"
    active_ids = [item_id for item_id in [*CLIENTS, *DOCUMENTS] if item_id not in {pending_client["id"], pending_document["id"]}]
    orphan_id = str(uuid.uuid4())
    dropped = [pending_client["id"], pending_document["id"], orphan_id]
    ordered = dropped + active_ids
    store.custom_results = [{"id": item_id, "score": 0.99 - 0.01 * index, "metadata": {"kind": "bogus"}} for index, item_id in enumerate(ordered)]
    response = client.get("/search", params={"q": SEARCH_CASES[0]["query"]}, headers=AUTH)
    assert response.status_code == 200
    body = response.json()
    # Ranking may reorder via the owner bonus, but dropped ids never appear
    # and the list still fills to 10 ACTIVE results sorted by returned score.
    assert len(body) == 10 and {item["id"] for item in body} <= set(active_ids)
    assert not ({item["id"] for item in body} & set(dropped))
    assert [item["score"] for item in body] == sorted((item["score"] for item in body), reverse=True)


def test_limit_parameter_is_not_supported_and_does_not_truncate(harness):
    """Passing limit does not change the fixed top-10 result size."""
    client, _app, _driver, store, _llm = harness
    active_ids = [*CLIENTS, *DOCUMENTS]
    store.custom_results = [{"id": item_id, "score": 0.99 - 0.01 * index, "metadata": {}} for index, item_id in enumerate(active_ids)]
    response = client.get("/search", params={"q": SEARCH_CASES[0]["query"], "limit": 2}, headers=AUTH)
    assert response.status_code == 200 and len(response.json()) == 10


def test_search_service_function_returns_top_ten_for_chat_reuse(harness):
    """The shared search_service.search function returns the truncated hydrated list directly."""
    _client, _app, driver, store, _llm = harness
    from app.services.search_service import search

    active_ids = [*CLIENTS, *DOCUMENTS]
    store.custom_results = [{"id": item_id, "score": 0.99 - 0.01 * index, "metadata": {}} for index, item_id in enumerate(active_ids)]
    results = search(driver, store, SEARCH_CASES[0]["query"])
    assert len(results) == 10 and {item["id"] for item in results} <= set(active_ids)
    assert [item["score"] for item in results] == sorted((item["score"] for item in results), reverse=True)
    assert len(store.query_calls) == 1 and store.query_calls[0][1] == 20 and store.query_calls[0][2] is None


def test_embedding_failure_503_names_embedding_service(harness):
    """A Pinecone embedding failure returns 503 naming the embedding service."""
    client, _app, _driver, store, _llm = harness
    store.fail_embed = True
    response = client.get("/search", params={"q": SEARCH_CASES[0]["query"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "embedding service unavailable"}
    assert store.query_calls == []


def test_query_failure_503_names_vector_store(harness):
    """A Pinecone query failure returns 503 naming the vector store."""
    client, _app, _driver, store, _llm = harness
    store.fail_query = True
    response = client.get("/search", params={"q": SEARCH_CASES[0]["query"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "vector store unavailable"}


def test_neo4j_failure_503_names_database(harness):
    """A Neo4j hydration failure returns 503 naming the database."""
    client, _app, driver, _store, _llm = harness
    driver.fail = True
    response = client.get("/search", params={"q": SEARCH_CASES[0]["query"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "database unavailable"}


def test_unavailable_vector_store_flag_503_without_calls(harness):
    """The startup unavailable flag returns 503 vector store unavailable before embedding."""
    client, app, _driver, store, _llm = harness
    app.state.vector_store_available = False
    response = client.get("/search", params={"q": SEARCH_CASES[0]["query"]}, headers=AUTH)
    assert response.status_code == 503 and response.json() == {"detail": "vector store unavailable"}
    assert store.embed_calls == [] and store.query_calls == []

"""Reconciler tests with fake Neo4j and Pinecone, loaded from the golden dataset."""

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services import search_service
from app.services.indexing_service import reconcile_pending, reembed_documents, run_background_loop
from app.settings import get_settings
from tests.conftest import load_golden

API_KEY = "test-api-key"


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
    """In-memory fake Neo4j driver storing Client, Document, and heartbeat state."""

    def __init__(self):
        """Initialise empty stores and heartbeat state."""
        self.clients = {}
        self.documents = {}
        self.calls = []
        self.heartbeat_last_seen = None
        self.heartbeat_server_now = None

    def session(self):
        """Return a fake session."""
        return FakeSession(self)

    def close(self):
        """Close the fake driver."""

    def handle(self, cypher, parameters):
        """Answer repository Cypher from the node stores."""
        self.calls.append((cypher, parameters))
        if cypher.startswith(("CREATE CONSTRAINT", "CREATE INDEX")):
            return []
        if "MERGE (h:SystemHeartbeat" in cypher:
            self.heartbeat_last_seen = self.heartbeat_server_now
            return []
        if "SystemHeartbeat" in cypher:
            return [FakeRecord(last_seen=self.heartbeat_last_seen)] if self.heartbeat_last_seen is not None else []
        if "RETURN 1" in cypher:
            return [FakeRecord(value=1)]
        if "MATCH (c:Client {vector_status: 'PENDING'})" in cypher:
            return [FakeRecord(c=dict(node)) for node in self.clients.values() if node["vector_status"] == "PENDING"]
        if "MATCH (d:Document {vector_status: 'PENDING'})" in cypher:
            return [FakeRecord(d=dict(node)) for node in self.documents.values() if node["vector_status"] == "PENDING"]
        if "MATCH (d:Document) RETURN d" in cypher:
            return [FakeRecord(d=dict(node)) for node in self.documents.values()]
        if "SET d.vector_status" in cypher:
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
        if "MATCH (c:Client {id: $id})" in cypher:
            node = self.clients.get(parameters["id"])
            return [FakeRecord(c=dict(node))] if node else []
        return []


class FakeVectorStore:
    """Fake Pinecone store recording embed, query, and upsert calls."""

    available = True

    def __init__(self):
        """Initialise call records, canned matches, and failure flags."""
        self.embed_calls = []
        self.upsert_calls = []
        self.query_results = []
        self.fail_upsert_times = 0

    def verify_index(self):
        """Report the fake index as available."""
        return True

    def embed(self, text, input_type="passage"):
        """Record the text and return a deterministic 1024-dimension vector."""
        self.embed_calls.append(text)
        return [0.1] * 1024

    def upsert(self, vector_id, vector, metadata):
        """Record the upsert, failing while fail_upsert_times remains."""
        self.upsert_calls.append((vector_id, list(vector), dict(metadata)))
        if self.fail_upsert_times > 0:
            self.fail_upsert_times -= 1
            raise RuntimeError("pinecone upsert down")

    def query(self, vector, top_k, filter=None):
        """Return the canned matches."""
        return list(self.query_results)


def golden_client(client_id):
    """Return one golden client by id."""
    return next(client for client in load_golden("clients.json")["clients"] if client["id"] == client_id)


def golden_document(document_id):
    """Return one golden document by id."""
    return next(doc for doc in load_golden("documents.json")["documents"] if doc["id"] == document_id)


def seed_client(driver, golden, status="ACTIVE"):
    """Store one golden client directly in the fake driver."""
    node = {"id": golden["id"], "first_name": golden["first_name"], "last_name": golden["last_name"], "email": golden["email"], "description": golden["description"], "social_links": list(golden["social_links"]), "vector_status": status}
    driver.clients[node["id"]] = node
    return node


def seed_document(driver, golden, status="PENDING"):
    """Store one golden document directly in the fake driver."""
    node = {"id": golden["id"], "client_id": golden["client_id"], "title": golden["title"], "content": golden["content"], "sha256": golden["sha256"], "type": golden["type"], "extracted_fields_json": json.dumps(golden["extracted_fields"]), "summary": golden["summary"], "vector_status": status, "created_at": golden["created_at"]}
    driver.documents[node["id"]] = node
    return node


def test_gd_dedup_005_pending_document_reconciled_same_id_and_search_visible():
    """gd-dedup-005: one run completes the PENDING document in place; search sees it only after."""
    driver, store = FakeDriver(), FakeVectorStore()
    client_golden = golden_client("11111111-1111-4111-8111-111111111111")
    doc_golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    seed_client(driver, client_golden)
    seed_document(driver, doc_golden, status="PENDING")
    store.query_results = [{"id": doc_golden["id"], "score": 0.99}]
    assert search_service.search(driver, store, "address proof") == []
    embed_before, upsert_before = len(store.embed_calls), len(store.upsert_calls)
    completed = reconcile_pending(driver, store)
    assert completed == {"clients": 0, "documents": 1}
    assert len(driver.documents) == 1 and driver.documents[doc_golden["id"]]["vector_status"] == "ACTIVE"
    assert store.embed_calls[embed_before:] == [doc_golden["_expected_embedding_text"]]
    vector_id, _vector, metadata = store.upsert_calls[upsert_before]
    assert vector_id == doc_golden["id"] and metadata == doc_golden["_expected_pinecone_metadata"]
    results = search_service.search(driver, store, "address proof")
    assert [result["id"] for result in results] == [doc_golden["id"]]
    embed_after, upsert_after = len(store.embed_calls), len(store.upsert_calls)
    assert reconcile_pending(driver, store) == {"clients": 0, "documents": 0}
    assert len(store.embed_calls) == embed_after and len(store.upsert_calls) == upsert_after
    assert len(driver.documents) == 1 and len(driver.clients) == 1


def test_pending_client_reconciled_with_golden_embedding_text():
    """A PENDING client is re-embedded from stored fields and flipped ACTIVE under the same UUID."""
    driver, store = FakeDriver(), FakeVectorStore()
    golden = golden_client("11111111-1111-4111-8111-111111111111")
    seed_client(driver, golden, status="PENDING")
    assert reconcile_pending(driver, store) == {"clients": 1, "documents": 0}
    assert driver.clients[golden["id"]]["vector_status"] == "ACTIVE" and len(driver.clients) == 1
    assert store.embed_calls == [golden["_expected_embedding_text"]]
    vector_id, _vector, metadata = store.upsert_calls[-1]
    assert vector_id == golden["id"] and metadata == golden["_expected_pinecone_metadata"]
    assert reconcile_pending(driver, store) == {"clients": 0, "documents": 0}
    assert len(store.upsert_calls) == 1


def test_failed_upsert_leaves_document_pending_for_next_run():
    """A Pinecone failure leaves the record PENDING and creates no duplicate node."""
    driver, store = FakeDriver(), FakeVectorStore()
    seed_client(driver, golden_client("11111111-1111-4111-8111-111111111111"))
    golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    seed_document(driver, golden, status="PENDING")
    store.fail_upsert_times = 99
    assert reconcile_pending(driver, store) == {"clients": 0, "documents": 0}
    assert driver.documents[golden["id"]]["vector_status"] == "PENDING" and len(driver.documents) == 1
    assert len(store.upsert_calls) == 3 and {call[0] for call in store.upsert_calls} == {golden["id"]}


def test_reembed_documents_rebuilds_active_vectors_with_owner_segment():
    """Backfill: an ACTIVE document stored before the owner segment existed is
    re-embedded under the same id with text ending in _expected_owner_text, so
    name/company queries (e.g. "John Doe Nevis Wealth address proof") reach it.
    Running it again re-upserts the same id — no new nodes or vectors."""
    driver, store = FakeDriver(), FakeVectorStore()
    seed_client(driver, golden_client("11111111-1111-4111-8111-111111111111"))
    golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    seed_document(driver, golden, status="ACTIVE")
    assert reembed_documents(driver, store) == {"documents": 1}
    assert store.embed_calls == [golden["_expected_embedding_text"]]
    assert store.embed_calls[0].startswith(golden["_expected_owner_text"]) and store.embed_calls[0].endswith(golden["_expected_owner_text"])
    vector_id, _vector, metadata = store.upsert_calls[-1]
    assert vector_id == golden["id"] and metadata == golden["_expected_pinecone_metadata"]
    assert len(driver.documents) == 1 and driver.documents[golden["id"]]["vector_status"] == "ACTIVE"
    assert reembed_documents(driver, store) == {"documents": 1}
    assert {call[0] for call in store.upsert_calls} == {golden["id"]} and len(driver.documents) == 1


def test_background_loop_runs_at_startup_then_every_interval_until_cancelled():
    """The loop reconciles immediately, sleeps 600 seconds between runs, and stops on cancellation."""
    driver, store = FakeDriver(), FakeVectorStore()
    seed_client(driver, golden_client("11111111-1111-4111-8111-111111111111"))
    golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    seed_document(driver, golden, status="PENDING")
    sleeps = []

    async def fake_sleep(seconds):
        """Record the interval and cancel the loop on the second sleep."""
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run_background_loop(driver, store, sleep=fake_sleep))
    assert sleeps == [600, 600]
    assert driver.documents[golden["id"]]["vector_status"] == "ACTIVE"


def test_lifespan_starts_background_task_and_cancels_it_on_shutdown(monkeypatch):
    """The app lifespan owns one background task and cancels it cleanly at shutdown."""
    monkeypatch.setenv("API_KEY", API_KEY)
    get_settings.cache_clear()
    driver, store = FakeDriver(), FakeVectorStore()
    app = create_app(neo4j_driver=driver, vector_store=store)
    with TestClient(app):
        task = app.state.background_task
        assert task is not None and not task.done()
    assert app.state.background_task.done()
    get_settings.cache_clear()

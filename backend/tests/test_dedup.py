"""Deduplication tests for gd-dedup-001 to gd-dedup-005, loaded from the golden dataset."""

from tests.conftest import load_golden
from tests.test_documents import AUTH, extraction_of, golden_document, harness, seed_document


def _case(case_id):
    """Return one golden dedup case by id."""
    return next(case for case in load_golden("dedup_cases.json")["cases"] if case["id"] == case_id)


def test_gd_dedup_001_exact_sha_200_duplicate_zero_gemini(harness):
    """gd-dedup-001: a case/whitespace SHA variant returns the existing document, no new work."""
    client, _app, driver, store, llm, _order = harness
    case = _case("gd-dedup-001")
    seed_document(driver, golden_document(case["existing_document_id"]))
    response = client.post(f"/clients/{case['client_id']}/documents", json=case["input"], headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    body = response.json()
    assert body["duplicate"] is case["expected"]["duplicate"] and body["id"] == case["expected"]["returned_id"]
    assert len(driver.documents) == 1 and store.upsert_calls == []
    assert llm.calls == [] and store.embed_calls == [] and store.query_calls == []


def test_gd_dedup_002_same_content_different_client_201_new_node(harness):
    """gd-dedup-002: identical content under another client creates a new document."""
    client, _app, driver, _store, llm, _order = harness
    case = _case("gd-dedup-002")
    golden = golden_document(case["existing_document_id"])
    seed_document(driver, golden)
    llm.outputs = [extraction_of(golden)]
    response = client.post(f"/clients/{case['client_id']}/documents", json=case["input"], headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    body = response.json()
    assert body["duplicate"] is case["expected"]["duplicate"] and body["id"] != golden["id"]
    assert body["client_id"] == case["client_id"] and len(driver.documents) == 2


def test_gd_dedup_003_fuzzy_above_threshold_200_duplicate(harness):
    """gd-dedup-003: a vector hit above 0.95 returns the hydrated ACTIVE document."""
    client, _app, driver, store, llm, _order = harness
    case = _case("gd-dedup-003")
    seed_document(driver, golden_document(case["existing_document_id"]))
    store.query_results = [{"id": case["existing_document_id"], "score": 0.99, "metadata": {"kind": "document"}}]
    assert 0.99 > case["expected"]["similarity_gt"]
    response = client.post(f"/clients/{case['client_id']}/documents", json=case["input"], headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    body = response.json()
    assert body["duplicate"] is True and body["id"] == case["expected"]["returned_id"]
    assert len(driver.documents) == 1 and store.upsert_calls == [] and llm.calls == []
    assert store.embed_calls == [case["input"]["content"]]
    _vec, top_k, filt = store.query_calls[-1]
    assert top_k == 10 and filt == {"kind": "document", "client_id": case["client_id"]}


def test_gd_dedup_004_at_threshold_is_new_document(harness):
    """gd-dedup-004: a vector hit at exactly 0.95 does not merge different documents."""
    client, _app, driver, store, llm, _order = harness
    case = _case("gd-dedup-004")
    golden = golden_document(case["existing_document_id"])
    seed_document(driver, golden)
    store.query_results = [{"id": golden["id"], "score": case["expected"]["similarity_lte"], "metadata": {"kind": "document"}}]
    llm.outputs = [extraction_of(golden)]
    response = client.post(f"/clients/{case['client_id']}/documents", json={"title": case["input"]["title"], "content": case["input"]["content"] + " A second distinct bill."}, headers=AUTH)
    assert response.status_code == 201
    assert response.json()["duplicate"] is False and len(driver.documents) == 2 and len(llm.calls) == 1


def test_gd_dedup_005_pending_sha_resumes_201_same_id(harness):
    """gd-dedup-005: a PENDING SHA hit resumes persistence under the same id, no Gemini call."""
    client, _app, driver, store, llm, _order = harness
    case = _case("gd-dedup-005")
    golden = golden_document(case["existing_document_id"])
    seed_document(driver, golden, status=case["setup"]["vector_status"])
    response = client.post(f"/clients/{case['client_id']}/documents", json={"title": golden["title"], "content": golden["content"]}, headers=AUTH)
    assert response.status_code == case["expected"]["status"]
    body = response.json()
    assert body["id"] == golden["id"] and body["duplicate"] is case["expected"]["duplicate"]
    assert len(driver.documents) == 1 and driver.documents[golden["id"]]["vector_status"] == "ACTIVE"
    assert llm.calls == [] and store.query_calls == []
    assert store.embed_calls == [golden["_expected_embedding_text"]]
    assert store.upsert_calls[-1][0] == golden["id"] and store.upsert_calls[-1][2] == golden["_expected_pinecone_metadata"]


def test_vector_dedup_ignores_pending_candidates(harness):
    """A PENDING vector candidate never triggers a duplicate; the pipeline continues."""
    client, _app, driver, store, llm, _order = harness
    case = _case("gd-dedup-003")
    golden = golden_document(case["existing_document_id"])
    seed_document(driver, golden, status="PENDING")
    store.query_results = [{"id": golden["id"], "score": 0.99, "metadata": {"kind": "document"}}]
    llm.outputs = [extraction_of(golden)]
    response = client.post(f"/clients/{case['client_id']}/documents", json={"title": "New Bill", "content": "A completely new utility bill body."}, headers=AUTH)
    assert response.status_code == 201 and len(driver.documents) == 2 and len(llm.calls) == 1

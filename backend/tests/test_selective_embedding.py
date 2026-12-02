"""Selective embedding tests against golden documents.json expectations."""

import hashlib

from app.services.document_service import build_embedding_text, build_pinecone_metadata, compute_sha256, select_extracted_fields
from app.services.embedding_text import build_owner_embedding_text
from tests.conftest import load_golden

CLIENTS = {client["id"]: client for client in load_golden("clients.json")["clients"]}


def test_all_golden_documents_sha_embedding_and_metadata():
    """All 8 documents match SHA, exact embedding text, includes, tail excludes, and metadata."""
    for golden in load_golden("documents.json")["documents"]:
        assert compute_sha256(golden["content"]) == golden["sha256"]
        assert hashlib.sha256(golden["_normalized_content_for_sha"].encode()).hexdigest() == golden["sha256"]
        selected = select_extracted_fields(golden["type"], golden["extracted_fields"])
        assert selected == golden["_expected_selected_fields"]
        owner = CLIENTS[golden["client_id"]]
        owner_text = build_owner_embedding_text(owner["first_name"], owner["last_name"], owner["email"])
        assert owner_text == golden["_expected_owner_text"]
        text = build_embedding_text(golden["title"], golden["content"], golden["summary"], golden["type"], golden["extracted_fields"], owner_text=owner_text)
        assert text == golden["_expected_embedding_text"]
        assert text.startswith(owner_text) and text.endswith(owner_text)
        base = f"{golden['title']} {golden['content']} {golden['summary']}"
        tail = text[text.index(base) + len(base):]
        for included in golden["_expected_embedding_includes"]:
            assert included in text
            if included in selected.values():
                assert included in tail
        for excluded in golden["_expected_embedding_excludes"]:
            assert excluded not in tail
        assert build_pinecone_metadata(golden["client_id"], golden["type"], golden["extracted_fields"]) == golden["_expected_pinecone_metadata"]


def test_other_type_excludes_technical_key_substrings():
    """Other keys containing id, number, date, time, timestamp, expiry, or amount are excluded."""
    fields = {"provider": "Vanguard", "portfolio_type": "index funds", "account_number": "1", "start_date": "2024", "valid_time": "x", "event_timestamp": "y", "expiry_note": "z", "total_amount_due": "9", "holder_id": "7", "notes": "keep me"}
    selected = select_extracted_fields("other", fields)
    assert selected == {"portfolio_type": "index funds", "notes": "keep me"}


def test_known_types_select_only_semantic_fields_in_plan_order():
    """Known types select only their PLAN 5.5 fields, ordered as listed."""
    assert list(select_extracted_fields("utility_bill", {"amount": "1", "address": "A", "provider": "P", "account_number": "N"})) == ["provider", "address"]
    assert list(select_extracted_fields("address_proof", {"issue_date": "D", "issuer": "I", "address": "A", "full_name": "F"})) == ["full_name", "address", "issuer"]
    assert select_extracted_fields("identity_doc", {"document_number": "N", "full_name": "F"}) == {"full_name": "F"}
    assert select_extracted_fields("income_proof", {"period": "2024", "employer": "E", "full_name": "F"}) == {"full_name": "F", "employer": "E"}

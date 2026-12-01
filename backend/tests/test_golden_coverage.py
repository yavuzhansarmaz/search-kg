"""Golden coverage audit: every golden case id is exercised by some offline test."""

import pathlib

from tests.conftest import load_golden

TESTS_DIR = pathlib.Path(__file__).parent


def _all_test_source():
    """Return the concatenated source of every test file except this audit."""
    return "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(TESTS_DIR.glob("test_*.py"))
        if path.name != "test_golden_coverage.py"
    )


def _case_ids():
    """Return every golden case id grouped by dataset file."""
    groups = {}
    groups["search"] = [case["id"] for case in load_golden("search_cases.json")["cases"]]
    groups["dedup"] = [case["id"] for case in load_golden("dedup_cases.json")["cases"]]
    groups["chat"] = [case["id"] for case in load_golden("chat_cases.json")["cases"]]
    groups["edge"] = [case["id"] for case in load_golden("edge_cases.json")["cases"]]
    extraction = load_golden("extraction_cases.json")
    groups["extract"] = [case["id"] for case in extraction["valid"]] + [case["id"] for case in extraction["invalid"]]
    return groups


def test_every_golden_case_id_is_exercised():
    """Each gd-* id appears literally or via a parametrized dataset iteration."""
    source = _all_test_source()
    prefix_owners = {
        "gd-search-": 'load_golden("search_cases.json")',
        "gd-chat-": 'load_golden("chat_cases.json")',
        "gd-dedup-": 'load_golden("dedup_cases.json")',
        "gd-edge-": 'load_golden("edge_cases.json")',
        "gd-extract-": 'load_golden("extraction_cases.json")',
    }
    missing = []
    for group, ids in _case_ids().items():
        for case_id in ids:
            prefix = next(key for key in prefix_owners if case_id.startswith(key))
            if case_id in source:
                continue
            if prefix_owners[prefix] in source and prefix in source:
                continue
            missing.append(case_id)
    assert missing == [], f"unexercised golden cases: {missing}"


def test_golden_clients_and_documents_fully_iterated():
    """All 5 golden clients and 8 golden documents are loaded and iterated in tests."""
    source = _all_test_source()
    assert len(load_golden("clients.json")["clients"]) == 5
    assert len(load_golden("documents.json")["documents"]) == 8
    assert 'load_golden("clients.json")["clients"]' in source
    assert 'load_golden("documents.json")["documents"]' in source
    assert {doc["type"] for doc in load_golden("documents.json")["documents"]} == {"utility_bill", "identity_doc", "address_proof", "income_proof", "other"}


def test_golden_schemas_present():
    """All 7 golden schemas exist and are referenced by the test suite."""
    schemas = load_golden("schemas.json")["schemas"]
    assert set(schemas) == {"ClientCreate", "Client", "DocumentCreate", "Document", "SearchResult", "ChatRequest", "ChatResponse"}
    assert 'load_golden("schemas.json")' in _all_test_source()

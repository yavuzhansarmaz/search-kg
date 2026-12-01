"""Gemini extraction validation tests for gd-extract-*, loaded from the golden dataset."""

import pytest
from pydantic import ValidationError

from app.schemas.document import GeminiExtraction
from tests.conftest import load_golden
from tests.test_documents import AUTH, golden_document, harness


def _valid(case_id):
    """Return one golden valid extraction case by id."""
    return next(case for case in load_golden("extraction_cases.json")["valid"] if case["id"] == case_id)


def _invalid(case_id):
    """Return one golden invalid extraction case by id."""
    return next(case for case in load_golden("extraction_cases.json")["invalid"] if case["id"] == case_id)


@pytest.mark.parametrize("case_id", ["gd-extract-valid-001", "gd-extract-valid-002"])
def test_gd_extract_valid_cases_pass_the_gate(case_id):
    """gd-extract-valid-001/002: known-type and other extractions validate unchanged."""
    case = _valid(case_id)
    extraction = GeminiExtraction.model_validate(case["llm_output"])
    assert extraction.type == case["llm_output"]["type"]
    assert extraction.extracted_fields == case["llm_output"]["extracted_fields"]
    assert extraction.summary == case["llm_output"]["summary"]


@pytest.mark.parametrize("case_id", ["gd-extract-invalid-001", "gd-extract-invalid-002", "gd-extract-invalid-003", "gd-extract-invalid-004"])
def test_gd_extract_invalid_cases_fail_the_gate(case_id):
    """gd-extract-invalid-001..004: unknown type, bad key, numeric value, and empty summary fail."""
    case = _invalid(case_id)
    with pytest.raises(ValidationError):
        GeminiExtraction.model_validate(case["llm_output"])


def test_gd_extract_invalid_005_raw_non_json_fails_the_gate():
    """gd-extract-invalid-005: unparseable raw output fails parsing before validation."""
    from app.services.document_service import _validate_extraction

    case = _invalid("gd-extract-invalid-005")
    with pytest.raises(Exception):
        _validate_extraction(case["llm_output_raw"])


@pytest.mark.parametrize("case_id", ["gd-extract-invalid-001", "gd-extract-invalid-002", "gd-extract-invalid-003", "gd-extract-invalid-004", "gd-extract-invalid-005"])
def test_invalid_after_one_corrective_retry_503_no_final_embed_or_persist(harness, case_id):
    """Each invalid case retries once, then 503 with only the provisional dedup embed and no persistence."""
    client, _app, driver, store, llm, _order = harness
    case = _invalid(case_id)
    bad = case.get("llm_output", case.get("llm_output_raw"))
    llm.outputs = [bad, bad]
    golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    content = "A brand new document body never stored before."
    response = client.post(f"/clients/{golden['client_id']}/documents", json={"title": "New Doc", "content": content}, headers=AUTH)
    assert response.status_code == case["expected"]["status_after_retry"] == 503
    if "detail" in case["expected"]:
        assert response.json() == {"detail": case["expected"]["detail"]}
    else:
        assert response.json() == {"detail": "llm service returned an invalid response"}
    assert len(llm.calls) == 2 and llm.calls[1][2]
    assert store.embed_calls == [content] and store.upsert_calls == [] and driver.documents == {}


def test_corrective_retry_can_recover_to_201(harness):
    """One invalid output followed by a valid corrective retry completes with 201."""
    client, _app, driver, store, llm, _order = harness
    case = _invalid("gd-extract-invalid-002")
    golden = golden_document("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    valid = {"type": golden["type"], "extracted_fields": dict(golden["extracted_fields"]), "summary": golden["summary"]}
    llm.outputs = [case["llm_output"], valid]
    response = client.post(f"/clients/{golden['client_id']}/documents", json={"title": golden["title"], "content": "An entirely new bill body for retry recovery."}, headers=AUTH)
    assert response.status_code == 201 and len(llm.calls) == 2 and llm.calls[1][2]
    assert len(driver.documents) == 1


def test_extraction_gate_rejects_long_values_and_too_many_other_keys():
    """Values over 200 chars, summaries over 1000 chars, and 21 other keys fail validation."""
    with pytest.raises(ValidationError):
        GeminiExtraction.model_validate({"type": "utility_bill", "extracted_fields": {"provider": "x" * 201}, "summary": "S."})
    with pytest.raises(ValidationError):
        GeminiExtraction.model_validate({"type": "other", "extracted_fields": {f"key_{i}": "v" for i in range(21)}, "summary": "S."})
    with pytest.raises(ValidationError):
        GeminiExtraction.model_validate({"type": "other", "extracted_fields": {"BadKey": "v"}, "summary": "S."})
    with pytest.raises(ValidationError):
        GeminiExtraction.model_validate({"type": "other", "extracted_fields": {}, "summary": "x" * 1001})
    with pytest.raises(ValidationError):
        GeminiExtraction.model_validate({"type": "other", "extracted_fields": {"nested": {"a": "b"}}, "summary": "S."})

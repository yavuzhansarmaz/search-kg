"""Chat service: reuse search retrieval, then answer only from that context."""

import json
from typing import Any

from app.clients.gemini_client import UNAVAILABLE_DETAIL as LLM_UNAVAILABLE_DETAIL
from app.repositories import document_repo
from app.services import search_service
from app.services.indexing_service import ServiceUnavailableError

NO_MATCH_ANSWER = "No matching clients or documents found."
DATABASE_UNAVAILABLE_DETAIL = "database unavailable"


def _parse_extracted_fields(node: dict) -> dict:
    """Parse a stored extracted_fields_json string into an object."""
    raw = node.get("extracted_fields_json", node.get("extracted_fields", {}))
    if isinstance(raw, dict):
        return dict(raw)
    try:
        parsed = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return dict(parsed) if isinstance(parsed, dict) else {}


def _context_item(driver: Any, source: dict) -> dict:
    """Enrich one search source with extracted fields for the Gemini context only."""
    item = dict(source)
    if item.get("kind") == "document":
        try:
            node = document_repo.get_document_by_id(driver, str(item["id"]))
        except Exception as exc:
            raise ServiceUnavailableError(DATABASE_UNAVAILABLE_DETAIL) from exc
        item["extracted_fields"] = _parse_extracted_fields(node) if node else {}
    return item


def build_context(driver: Any, sources: list[dict]) -> str:
    """Build the Gemini context from kind, names/titles, emails, summaries, extracted fields, and scores."""
    return json.dumps([_context_item(driver, source) for source in sources], ensure_ascii=False, sort_keys=True)


def chat(driver: Any, vector_store: Any, llm: Any, question: str, *, vector_store_available: bool = True) -> dict:
    """Answer one question from the identical search pipeline, or the fixed no-match answer."""
    sources = search_service.search(driver, vector_store, question.strip(), vector_store_available=vector_store_available)
    if not sources:
        return {"answer": NO_MATCH_ANSWER, "sources": []}
    context = build_context(driver, sources)
    if llm is None:
        raise ServiceUnavailableError(LLM_UNAVAILABLE_DETAIL)
    try:
        answer = llm.answer_question(question.strip(), context)
    except ServiceUnavailableError:
        raise
    except Exception as exc:
        raise ServiceUnavailableError(LLM_UNAVAILABLE_DETAIL) from exc
    if not isinstance(answer, str) or not answer.strip():
        raise ServiceUnavailableError(LLM_UNAVAILABLE_DETAIL)
    return {"answer": answer.strip(), "sources": sources}

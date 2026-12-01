"""Shared embedding-text builders used by ingestion and reconciliation."""

import json
import re

TECHNICAL_KEY_PARTS = ("id", "number", "date", "time", "timestamp", "expiry", "amount")
SELECTED_FIELDS: dict[str, tuple[str, ...]] = {
    "utility_bill": ("provider", "address"),
    "identity_doc": ("full_name",),
    "address_proof": ("full_name", "address", "issuer"),
    "income_proof": ("full_name", "employer"),
}


def build_client_embedding_text(first_name: str, last_name: str, email: str, description: str) -> str:
    """Build the exact client embedding text with email-parts enrichment."""
    email_parts = " ".join(part for part in re.split(r"[^0-9A-Za-z]+", email) if part)
    return first_name + " " + last_name + " " + email + " " + email_parts + " " + description


def select_extracted_fields(doc_type: str, extracted_fields: dict[str, str]) -> dict[str, str]:
    """Select only the semantically meaningful extracted values for embedding and metadata."""
    if doc_type == "other":
        return {key: value for key, value in extracted_fields.items() if not any(part in key.lower() for part in TECHNICAL_KEY_PARTS)}
    return {key: extracted_fields[key] for key in SELECTED_FIELDS.get(doc_type, ()) if key in extracted_fields}


def _label(key: str) -> str:
    """Render a snake_case field key as a title-case embedding label."""
    return key.replace("_", " ").title()


def build_document_embedding_text(title: str, content: str, summary: str, doc_type: str, extracted_fields: dict[str, str]) -> str:
    """Build title plus content plus summary with the labelled selective tail."""
    base = f"{title} {content} {summary}"
    selected = select_extracted_fields(doc_type, extracted_fields)
    if not selected:
        return base
    tail = ". ".join(f"{_label(key)}: {value}" for key, value in selected.items())
    return f"{base} {tail}"


def build_document_metadata(client_id: str, doc_type: str, extracted_fields: dict[str, str]) -> dict:
    """Build Pinecone metadata from kind, client, type, and the selected values."""
    return {"kind": "document", "client_id": client_id, "type": doc_type, **select_extracted_fields(doc_type, extracted_fields)}


def build_client_metadata(client: dict) -> dict:
    """Build Pinecone metadata for one client from its stored fields."""
    return {"kind": "client", "client_id": str(client["id"]), "email": client["email"]}


def parse_extracted_fields(node: dict) -> dict[str, str]:
    """Parse a stored extracted_fields_json string into an object."""
    raw = node.get("extracted_fields_json", node.get("extracted_fields", {}))
    if isinstance(raw, dict):
        return dict(raw)
    try:
        parsed = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return dict(parsed) if isinstance(parsed, dict) else {}

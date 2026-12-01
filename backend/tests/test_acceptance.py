"""Real-service acceptance for gd-search-001 and gd-search-002; skipped without live keys."""

import json
import os
import pathlib
import time

import httpx
import pytest

REQUIRED_ENV = ("PINECONE_API_KEY", "GEMINI_API_KEY", "NEO4J_URI", "API_KEY")
GOLDEN = pathlib.Path(__file__).parents[2] / "golden_dataset"

pytestmark = pytest.mark.skipif(
    not all(os.environ.get(name) for name in REQUIRED_ENV),
    reason="live acceptance requires PINECONE_API_KEY, GEMINI_API_KEY, NEO4J_URI and API_KEY",
)


def _seed_payloads():
    """Return the John Doe client and utility-bill payloads from the golden dataset."""
    clients = json.loads((GOLDEN / "clients.json").read_text(encoding="utf-8"))["clients"]
    documents = json.loads((GOLDEN / "documents.json").read_text(encoding="utf-8"))["documents"]
    client = next(item for item in clients if item["email"] == "john.doe@wealthplatform.com")
    document = next(item for item in documents if item["client_id"] == client["id"] and item["type"] == "utility_bill")
    return (
        {key: client[key] for key in ("first_name", "last_name", "email", "description", "social_links")},
        {key: document[key] for key in ("title", "content")},
    )


def _poll_search(client, base, headers, query, predicate):
    """Poll one search for up to 30 seconds until the predicate matches a result."""
    deadline = time.monotonic() + 30.0
    last = []
    while time.monotonic() < deadline:
        response = client.get(f"{base}/search", params={"q": query}, headers=headers)
        response.raise_for_status()
        last = response.json()
        if any(predicate(item) for item in last):
            return last
        time.sleep(2.0)
    return last


def test_real_services_gd_search_001_and_002():
    """Seed via the public API, then poll both canonical searches on real services."""
    base = (os.environ.get("API_BASE_URL") or os.environ.get("BACKEND_URL") or "http://localhost:8000").rstrip("/")
    headers = {"X-API-Key": os.environ["API_KEY"]}
    client_payload, document_payload = _seed_payloads()
    with httpx.Client(timeout=60.0) as client:
        created = client.post(f"{base}/clients", json=client_payload, headers=headers)
        assert created.status_code in (201, 409), created.text
        if created.status_code == 409:
            client_id = str(created.json().get("existing_id") or "")
            if not client_id:
                listing = client.get(f"{base}/clients", headers=headers)
                listing.raise_for_status()
                client_id = str(next(item["id"] for item in listing.json() if item["email"] == client_payload["email"]))
        else:
            client_id = str(created.json()["id"])
        posted = client.post(f"{base}/clients/{client_id}/documents", json=document_payload, headers=headers)
        assert posted.status_code in (200, 201), posted.text
        wealth = _poll_search(client, base, headers, "WealthPlatform", lambda item: item.get("email") == "john.doe@wealthplatform.com")
        assert any(item.get("kind") == "client" and item.get("email") == "john.doe@wealthplatform.com" for item in wealth), wealth
        address = _poll_search(client, base, headers, "address proof", lambda item: item.get("kind") == "document" and item.get("type") == "utility_bill")
        assert any(item.get("kind") == "document" and item.get("type") == "utility_bill" for item in address), address

"""Seed John Doe and his utility bill through the public API."""

import json
import os
import pathlib
import sys
from typing import Any

import httpx

GOLDEN = pathlib.Path(__file__).parents[2] / "golden_dataset"


def load_seed_data(golden_dir: pathlib.Path = GOLDEN) -> tuple[dict, dict]:
    """Load the John Doe client and his utility bill from the golden dataset."""
    clients = json.loads((golden_dir / "clients.json").read_text(encoding="utf-8"))["clients"]
    documents = json.loads((golden_dir / "documents.json").read_text(encoding="utf-8"))["documents"]
    client = next(item for item in clients if item["email"] == "john.doe@wealthplatform.com")
    document = next(item for item in documents if item["client_id"] == client["id"] and item["type"] == "utility_bill")
    client_payload = {key: client[key] for key in ("first_name", "last_name", "email", "description", "social_links")}
    document_payload = {key: document[key] for key in ("title", "content")}
    return client_payload, document_payload


def _detail(response: httpx.Response) -> str:
    """Return a short error detail from one API response."""
    try:
        return str(response.json().get("detail", response.text))
    except Exception:
        return response.text


def seed(client: httpx.Client, base_url: str, api_key: str) -> dict:
    """Seed once via the API, treating 409 and duplicates as already seeded."""
    base = base_url.rstrip("/")
    headers = {"X-API-Key": api_key}
    client_payload, document_payload = load_seed_data()
    response = client.post(f"{base}/clients", json=client_payload, headers=headers)
    if response.status_code == 201:
        client_id, client_status = str(response.json()["id"]), "created"
    elif response.status_code == 409:
        body = response.json()
        client_id = str(body.get("existing_id") or "")
        if not client_id:
            listing = client.get(f"{base}/clients", headers=headers)
            listing.raise_for_status()
            match = next((item for item in listing.json() if item.get("email") == client_payload["email"]), None)
            if match is None:
                raise RuntimeError("client returned 409 without existing_id and was not found in client list")
            client_id = str(match["id"])
        client_status = "already seeded"
    else:
        raise RuntimeError(f"POST /clients failed ({response.status_code}): {_detail(response)}")
    response = client.post(f"{base}/clients/{client_id}/documents", json=document_payload, headers=headers)
    if response.status_code == 201 and not response.json().get("duplicate"):
        document_id, document_status = str(response.json()["id"]), "created"
    elif response.status_code in (200, 201) and response.json().get("duplicate"):
        document_id, document_status = str(response.json()["id"]), "already seeded"
    else:
        raise RuntimeError(f"POST /clients/{client_id}/documents failed ({response.status_code}): {_detail(response)}")
    return {"client_id": client_id, "client": client_status, "document_id": document_id, "document": document_status}


def main(transport: Any = None) -> int:
    """Seed from API_BASE_URL and API_KEY, or exit non-zero with a clear error."""
    base_url = os.environ.get("API_BASE_URL", "").strip()
    api_key = os.environ.get("API_KEY", "").strip()
    if not base_url or not api_key:
        print("error: API_BASE_URL and API_KEY must both be set", file=sys.stderr)
        return 2
    try:
        with httpx.Client(transport=transport, timeout=60.0) as client:
            result = seed(client, base_url, api_key)
    except Exception as exc:
        print(f"error: seeding failed: {exc}", file=sys.stderr)
        return 1
    print(f"client {result['client_id']}: {result['client']}; document {result['document_id']}: {result['document']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

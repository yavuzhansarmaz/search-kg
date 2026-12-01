"""Create the search-kg Pinecone index idempotently."""

import os
import sys
from typing import Any

INDEX_NAME = "search-kg"
DIMENSION = 1024
METRIC = "cosine"


def _field(value: Any, name: str) -> Any:
    """Read a field from an SDK object or mapping."""
    if isinstance(value, dict):
        return value.get(name)
    return getattr(value, name, None)


def _exists(client: Any) -> bool:
    """Return True when the search-kg index already exists."""
    if hasattr(client, "has_index"):
        return bool(client.has_index(INDEX_NAME))
    indexes = client.list_indexes()
    names = indexes.names() if hasattr(indexes, "names") else [_field(item, "name") for item in indexes]
    return INDEX_NAME in list(names)


def ensure_index(client: Any) -> str:
    """Create search-kg when missing and verify its dimension and metric."""
    if _exists(client):
        description = client.describe_index(INDEX_NAME)
        dimension = _field(description, "dimension")
        metric = _field(description, "metric")
        if dimension != DIMENSION:
            raise RuntimeError(f"index {INDEX_NAME} dimension {dimension} != {DIMENSION}")
        if metric not in (None, METRIC):
            raise RuntimeError(f"index {INDEX_NAME} metric {metric} != {METRIC}")
        return "exists"
    try:
        from pinecone import ServerlessSpec
        spec: Any = ServerlessSpec(cloud="aws", region="us-east-1")
    except Exception:
        spec = {"serverless": {"cloud": "aws", "region": "us-east-1"}}
    try:
        client.create_index(name=INDEX_NAME, dimension=DIMENSION, metric=METRIC, spec=spec)
    except TypeError:
        client.create_index(INDEX_NAME, dimension=DIMENSION, metric=METRIC, spec=spec)
    return "created"


def main(client_factory: Any = None) -> int:
    """Create the index, or exit non-zero with a clear error when unconfigured."""
    api_key = os.environ.get("PINECONE_API_KEY", "").strip()
    if not api_key:
        print("error: PINECONE_API_KEY is not set", file=sys.stderr)
        return 2
    try:
        if client_factory is not None:
            client = client_factory(api_key=api_key)
        else:
            from pinecone import Pinecone
            client = Pinecone(api_key=api_key)
        result = ensure_index(client)
    except Exception as exc:
        print(f"error: failed to ensure Pinecone index {INDEX_NAME}: {exc}", file=sys.stderr)
        return 1
    print(f"Pinecone index {INDEX_NAME}: {result} (dimension={DIMENSION}, metric={METRIC})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

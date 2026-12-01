"""Pinecone vector-store interface and startup index check only."""

import logging
from typing import Any, Protocol

logger = logging.getLogger(__name__)

INDEX_NAME = "search-kg"
EXPECTED_DIMENSION = 1024
UNAVAILABLE_DETAIL = "vector store unavailable"


class VectorStoreClient(Protocol):
    """Mockable vector-store surface used by startup and later phases."""

    available: bool

    def verify_index(self) -> bool:
        """Return True when the expected index exists at the expected dimension."""
        ...


def _field(value: Any, name: str) -> Any:
    """Read a field from an SDK object or mapping."""
    if isinstance(value, dict):
        return value.get(name)
    return getattr(value, name, None)


class PineconeClient:
    """Real Pinecone client limited to index verification in Phase 1."""

    def __init__(self, api_key: str = "", index_name: str = INDEX_NAME, expected_dimension: int = EXPECTED_DIMENSION, pinecone_factory: Any = None) -> None:
        """Store configuration without contacting Pinecone."""
        self.api_key = api_key
        self.index_name = index_name
        self.expected_dimension = expected_dimension
        self._pinecone_factory = pinecone_factory
        self.available = False
        self.last_error: str | None = None

    def _client(self) -> Any:
        """Build the Pinecone SDK client lazily."""
        if self._pinecone_factory is not None:
            return self._pinecone_factory(api_key=self.api_key)
        from pinecone import Pinecone

        return Pinecone(api_key=self.api_key)

    def _index_exists(self, client: Any) -> bool:
        """Return True when the configured index is listed by Pinecone."""
        if hasattr(client, "has_index"):
            return bool(client.has_index(self.index_name))
        indexes = client.list_indexes()
        names = indexes.names() if hasattr(indexes, "names") else [_field(item, "name") for item in indexes]
        return self.index_name in list(names)

    def verify_index(self) -> bool:
        """Check index existence and dimension; log and return False on any failure."""
        self.available = False
        if not self.api_key:
            self.last_error = "PINECONE_API_KEY is not configured"
            logger.error("Pinecone index verification failed: %s", self.last_error)
            return False
        try:
            client = self._client()
            if not self._index_exists(client):
                raise RuntimeError(f"index {self.index_name} does not exist")
            description = client.describe_index(self.index_name)
            dimension = _field(description, "dimension")
            if dimension is None and isinstance(description, dict):
                dimension = description.get("spec", {}).get("dimension")
            if dimension != self.expected_dimension:
                raise RuntimeError(f"index dimension {dimension} != {self.expected_dimension}")
        except Exception as exc:
            self.last_error = str(exc)
            logger.error("Pinecone index verification failed: %s", exc)
            return False
        self.available = True
        self.last_error = None
        return True

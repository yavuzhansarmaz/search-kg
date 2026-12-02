"""Pinecone vector-store interface, index check, embedding, upsert, and query."""

import logging
from typing import Any, Protocol

logger = logging.getLogger(__name__)

INDEX_NAME = "search-kg"
EXPECTED_DIMENSION = 1024
EMBED_MODEL = "llama-text-embed-v2"
UNAVAILABLE_DETAIL = "vector store unavailable"


class VectorStoreClient(Protocol):
    """Mockable vector-store surface used by startup and later phases."""

    available: bool

    def verify_index(self) -> bool:
        """Return True when the expected index exists at the expected dimension."""
        ...

    def embed(self, text: str, input_type: str = "passage") -> list[float]:
        """Embed one text at the explicit expected dimension ("passage" for stored texts, "query" for search queries)."""
        ...

    def upsert(self, vector_id: str, vector: list[float], metadata: dict) -> None:
        """Upsert one vector under the given id with retrieval metadata."""
        ...

    def query(self, vector: list[float], top_k: int, filter: dict | None = None) -> list[dict]:
        """Query vectors and return id, score, and metadata dicts."""
        ...


def _field(value: Any, name: str) -> Any:
    """Read a field from an SDK object or mapping."""
    if isinstance(value, dict):
        return value.get(name)
    return getattr(value, name, None)


class PineconeClient:
    """Real Pinecone client behind the mockable VectorStoreClient interface."""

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

    def _index(self) -> Any:
        """Build the configured Pinecone index handle."""
        if not self.api_key:
            raise RuntimeError("PINECONE_API_KEY is not configured")
        return self._client().Index(self.index_name)

    def embed(self, text: str, input_type: str = "passage") -> list[float]:
        """Embed one text via Pinecone Inference at an explicit 1024 dimensions.

        llama-text-embed-v2 is asymmetric: stored texts must use
        input_type="passage" and search queries input_type="query" — a
        query embedded as a passage lands in the wrong space and ranks
        short client texts above the matching documents.
        """
        if input_type not in ("passage", "query"):
            raise ValueError(f"input_type must be 'passage' or 'query', got {input_type!r}")
        if not self.api_key:
            raise RuntimeError("PINECONE_API_KEY is not configured")
        result = self._client().inference.embed(model=EMBED_MODEL, inputs=[text], parameters={"input_type": input_type, "dimension": self.expected_dimension})
        data = _field(result, "data") or []
        if not data:
            raise RuntimeError("embedding service returned no embeddings")
        values = _field(data[0], "values")
        if values is None and isinstance(data[0], dict):
            values = data[0].get("values")
        vector = [float(value) for value in (values or [])]
        if len(vector) != self.expected_dimension:
            raise RuntimeError(f"embedding dimension {len(vector)} != {self.expected_dimension}")
        return vector

    def upsert(self, vector_id: str, vector: list[float], metadata: dict) -> None:
        """Upsert one vector under the given id with retrieval metadata."""
        self._index().upsert(vectors=[(vector_id, list(vector), dict(metadata))])

    def query(self, vector: list[float], top_k: int, filter: dict | None = None) -> list[dict]:
        """Query vectors and return plain id, score, and metadata dicts."""
        response = self._index().query(vector=list(vector), top_k=top_k, filter=filter, include_metadata=True)
        matches = _field(response, "matches") or []
        results = []
        for match in matches:
            metadata = _field(match, "metadata")
            results.append({"id": _field(match, "id"), "score": _field(match, "score"), "metadata": dict(metadata or {})})
        return results

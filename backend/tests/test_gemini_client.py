"""Gemini client lifecycle regression tests."""

import json

from app.clients.gemini_client import GeminiClient


class _FakeModels:
    """Fake models endpoint that fails if its owning client was closed."""

    def __init__(self, client):
        """Store the owning fake client."""
        self._client = client

    def generate_content(self, model, contents, config=None):
        """Return JSON text for extraction or plain text for answers."""
        if self._client.closed:
            raise RuntimeError("Cannot send a request, as the client has been closed.")
        self._client.generate_calls.append((model, contents, config))
        if config is not None:
            text = json.dumps({"type": "other", "extracted_fields": {}, "summary": "S."})
        else:
            text = "Grounded answer."
        return type("Response", (), {"text": text, "parsed": None})()


class _FakeClient:
    """Fake Gemini SDK client recording closure and generate calls."""

    def __init__(self):
        """Initialise as open with no calls."""
        self.closed = False
        self.generate_calls = []
        self.models = _FakeModels(self)

    def close(self):
        """Mark the client closed, as SDK cleanup would."""
        self.closed = True


def _counting_factory(created):
    """Build a factory that records every client it creates."""

    def factory(api_key):
        client = _FakeClient()
        created.append((api_key, client))
        return client

    return factory


def test_client_is_cached_and_factory_called_once():
    """Two _client() calls return the same instance via one factory call."""
    created = []
    gemini = GeminiClient(api_key="k", model="test-model", genai_factory=_counting_factory(created))
    first = gemini._client()
    second = gemini._client()
    assert first is second
    assert len(created) == 1
    assert created[0][0] == "k"


def test_extract_and_answer_reuse_cached_client():
    """extract_document and answer_question share the cached, open client."""
    created = []
    gemini = GeminiClient(api_key="k", model="test-model", genai_factory=_counting_factory(created))
    result = gemini.extract_document("T", "body")
    answer = gemini.answer_question("Who?", "kind: client")
    assert result == {"type": "other", "extracted_fields": {}, "summary": "S."}
    assert answer == "Grounded answer."
    assert len(created) == 1
    client = created[0][1]
    assert client.closed is False
    assert len(client.generate_calls) == 2

"""Gemini client lifecycle regression tests."""

import json

from app.clients.gemini_client import HTTP_RETRY_ATTEMPTS, HTTP_TIMEOUT_MS, GeminiClient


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
        is_structured = getattr(config, "response_mime_type", None) or (config.get("response_mime_type") if isinstance(config, dict) else None)
        if is_structured:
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

    def factory(api_key, http_options=None):
        client = _FakeClient()
        created.append((api_key, client, http_options))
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


def _http_options_of(config):
    """Return http_options from a GenerateContentConfig or fallback dict."""
    if isinstance(config, dict):
        return config.get("http_options")
    return getattr(config, "http_options", None)


def _timeout_and_attempts(http_options):
    """Return (timeout_ms, retry attempts) from object or dict http options."""
    if isinstance(http_options, dict):
        retry = http_options.get("retry_options") or {}
        return http_options.get("timeout"), (retry.get("attempts") if isinstance(retry, dict) else getattr(retry, "attempts", None))
    retry = getattr(http_options, "retry_options", None)
    return getattr(http_options, "timeout", None), getattr(retry, "attempts", None)


def test_generate_configs_bound_http_timeout_and_retries():
    """Extraction config and client construction carry a finite timeout, no hidden retries."""
    created = []
    gemini = GeminiClient(api_key="k", model="test-model", genai_factory=_counting_factory(created))
    gemini.extract_document("T", "body")
    gemini.answer_question("Who?", "kind: client")
    calls = created[0][1].generate_calls
    assert len(calls) == 2
    extract_config = calls[0][2]
    assert extract_config is not None
    timeout, attempts = _timeout_and_attempts(_http_options_of(extract_config))
    assert timeout == HTTP_TIMEOUT_MS
    assert attempts == HTTP_RETRY_ATTEMPTS
    assert calls[1][2] is None  # answer keeps its no-config contract
    # Chat is bounded instead by the http_options passed at client construction.
    client_timeout, client_attempts = _timeout_and_attempts(created[0][2])
    assert client_timeout == HTTP_TIMEOUT_MS
    assert client_attempts == HTTP_RETRY_ATTEMPTS
    assert HTTP_TIMEOUT_MS == 60_000
    assert HTTP_RETRY_ATTEMPTS == 1


def test_answer_question_is_bounded_by_client_http_options():
    """answer_question alone is time-bounded via client-level http_options, without a config."""
    created = []
    gemini = GeminiClient(api_key="k", model="test-model", genai_factory=_counting_factory(created))
    assert gemini.answer_question("Who?", "kind: client") == "Grounded answer."
    assert len(created) == 1
    timeout, attempts = _timeout_and_attempts(created[0][2])
    assert timeout == HTTP_TIMEOUT_MS == 60_000
    assert attempts == HTTP_RETRY_ATTEMPTS == 1
    calls = created[0][1].generate_calls
    assert len(calls) == 1 and calls[0][2] is None


def test_legacy_api_key_only_factory_still_works():
    """Factories accepting only api_key (existing doubles) are not broken by client options."""
    fake = _FakeClient()
    gemini = GeminiClient(api_key="k", model="test-model", genai_factory=lambda api_key: fake)
    assert gemini.answer_question("Who?", "kind: client") == "Grounded answer."
    assert gemini.extract_document("T", "body") == {"type": "other", "extracted_fields": {}, "summary": "S."}

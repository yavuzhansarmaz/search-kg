"""Gemini structured-extraction client behind a mockable interface."""

import inspect
import json
import logging
from typing import Any, Protocol

logger = logging.getLogger(__name__)

UNAVAILABLE_DETAIL = "llm service unavailable"
INVALID_DETAIL = "llm service returned an invalid response"

# Bound every Gemini HTTP request: the SDK default timeout is None (wait
# forever), so a stalled/overloaded model response hangs the caller
# indefinitely. 60s is well above observed healthy latency (~2-9s).
HTTP_TIMEOUT_MS = 60_000
HTTP_RETRY_ATTEMPTS = 1

RESPONSE_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": ["utility_bill", "identity_doc", "address_proof", "income_proof", "other"]},
        "extracted_fields": {"type": "object", "additionalProperties": {"type": "string"}},
        "summary": {"type": "string"},
    },
    "required": ["type", "extracted_fields", "summary"],
    "additionalProperties": False,
}

PROMPT = (
    "Extract structured fields and a short English summary from this document. "
    "Return JSON with type (one of utility_bill, identity_doc, address_proof, income_proof, other), "
    "extracted_fields (flat string values only, omit absent fields; utility_bill: provider, account_number, "
    "billing_period, amount, address; identity_doc: full_name, document_number, date_of_birth, expiry_date; "
    "address_proof: full_name, address, issuer, issue_date; income_proof: full_name, employer, income_amount, "
    "period; other: free-form snake_case keys), and summary."
)

ANSWER_PROMPT = (
    "Answer the question using only the context below. Do not use outside knowledge and do not invent "
    "clients, documents, names, emails, summaries, extracted fields, or scores that are not in the context. "
    "If the context does not answer the question, say so based only on the context."
)


class ExtractionClient(Protocol):
    """Mockable LLM surface used by the document pipeline."""

    def extract_document(self, title: str, content: str, correction_errors: list[str] | None = None) -> Any:
        """Return one raw extraction result for a document."""
        ...


class AnswerClient(Protocol):
    """Mockable LLM surface used by chat."""

    def answer_question(self, question: str, context: str) -> str:
        """Return one answer grounded only in the supplied context."""
        ...


class GeminiClient:
    """Real Gemini client using the configured GEMINI_MODEL."""

    def __init__(self, api_key: str = "", model: str = "", genai_factory: Any = None) -> None:
        """Store configuration without contacting Gemini."""
        self.api_key = api_key
        self.model = model
        self._genai_factory = genai_factory
        self._client_instance: Any = None

    def _client(self) -> Any:
        """Build the Gemini SDK client lazily once and keep it alive for reuse."""
        if self._client_instance is not None:
            return self._client_instance
        if self._genai_factory is not None:
            # Bound every request (extraction and chat) at client construction
            # so call sites keep their shapes; legacy test factories that only
            # accept api_key keep working unchanged.
            try:
                params = inspect.signature(self._genai_factory).parameters
            except (TypeError, ValueError):
                params = {}
            accepts_http_options = "http_options" in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
            if accepts_http_options:
                self._client_instance = self._genai_factory(api_key=self.api_key, http_options=self._http_options())
            else:
                self._client_instance = self._genai_factory(api_key=self.api_key)
            return self._client_instance
        from google import genai

        self._client_instance = genai.Client(api_key=self.api_key, http_options=self._http_options())
        return self._client_instance

    def _http_options(self) -> Any:
        """Build bounded HTTP options: finite timeout, no hidden retries."""
        try:
            from google.genai import types

            return types.HttpOptions(timeout=HTTP_TIMEOUT_MS, retry_options=types.HttpRetryOptions(attempts=HTTP_RETRY_ATTEMPTS))
        except Exception:
            return {"timeout": HTTP_TIMEOUT_MS, "retry_options": {"attempts": HTTP_RETRY_ATTEMPTS}}

    def _config(self) -> Any:
        """Build the structured-output generation config."""
        try:
            from google.genai import types

            return types.GenerateContentConfig(response_mime_type="application/json", response_json_schema=RESPONSE_JSON_SCHEMA, http_options=self._http_options())
        except Exception:
            return {"response_mime_type": "application/json", "response_json_schema": RESPONSE_JSON_SCHEMA, "http_options": self._http_options()}

    def extract_document(self, title: str, content: str, correction_errors: list[str] | None = None) -> Any:
        """Call Gemini once for extraction plus summary, returning parsed JSON or raw text."""
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        if not self.model:
            raise RuntimeError("GEMINI_MODEL is not configured")
        prompt = f"{PROMPT}\nTitle: {title}\nContent:\n{content}"
        if correction_errors:
            prompt += "\nYour previous output was invalid: " + "; ".join(correction_errors) + ". Return corrected JSON only."
        response = self._client().models.generate_content(model=self.model, contents=prompt, config=self._config())
        parsed = getattr(response, "parsed", None)
        if parsed is not None:
            return parsed
        text = getattr(response, "text", None)
        if text is None and isinstance(response, dict):
            text = response.get("text")
        if text is None:
            raise RuntimeError("llm service returned no text")
        try:
            return json.loads(text)
        except (TypeError, ValueError):
            return text

    def answer_question(self, question: str, context: str) -> str:
        """Call Gemini once to answer a question only from the supplied context."""
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        if not self.model:
            raise RuntimeError("GEMINI_MODEL is not configured")
        prompt = f"{ANSWER_PROMPT}\nQuestion: {question}\nContext:\n{context}"
        response = self._client().models.generate_content(model=self.model, contents=prompt)
        text = getattr(response, "text", None)
        if text is None and isinstance(response, dict):
            text = response.get("text")
        if text is None or not str(text).strip():
            raise RuntimeError("llm service returned no text")
        return str(text).strip()

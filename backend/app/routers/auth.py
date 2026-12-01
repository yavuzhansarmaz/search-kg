"""X-API-Key authentication dependency for every non-health endpoint."""

import secrets

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

api_key_header = APIKeyHeader(name="X-API-Key", scheme_name="ApiKeyAuth", auto_error=False)


def require_api_key(api_key: str | None = Security(api_key_header)) -> None:
    """Reject missing or wrong API keys with 401, including when no key is configured."""
    from app.settings import get_settings

    expected = get_settings().api_key
    if not expected or not api_key or not secrets.compare_digest(api_key, expected):
        raise HTTPException(status_code=401, detail="invalid or missing API key")

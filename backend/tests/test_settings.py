"""Tests for environment-based settings."""

from app.settings import Settings


def test_settings_load_from_env(monkeypatch) -> None:
    """Settings values are read from environment variables."""
    monkeypatch.setenv("NEO4J_URI", "bolt://localhost:7687")
    monkeypatch.setenv("NEO4J_USERNAME", "neo4j")
    monkeypatch.setenv("NEO4J_PASSWORD", "placeholder-password")
    monkeypatch.setenv("PINECONE_API_KEY", "placeholder-pinecone-key")
    monkeypatch.setenv("GEMINI_API_KEY", "placeholder-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "placeholder-model")
    monkeypatch.setenv("API_KEY", "placeholder-api-key")
    monkeypatch.setenv("FRONTEND_ORIGIN", "http://localhost:3000")
    settings = Settings()
    assert settings.neo4j_uri == "bolt://localhost:7687"
    assert settings.neo4j_username == "neo4j"
    assert settings.gemini_model == "placeholder-model"
    assert settings.frontend_origin == "http://localhost:3000"


def test_settings_missing_optional_values_do_not_crash(monkeypatch) -> None:
    """Import and construction succeed with no keys set."""
    for name in ("NEO4J_URI", "NEO4J_PASSWORD", "PINECONE_API_KEY", "GEMINI_API_KEY", "API_KEY"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None)
    assert settings.pinecone_api_key == ""
    assert settings.frontend_origin == "http://localhost:3000"

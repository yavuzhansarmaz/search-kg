"""Environment-based application settings."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    neo4j_uri: str = ""
    neo4j_username: str = ""
    neo4j_password: str = ""
    pinecone_api_key: str = ""
    gemini_api_key: str = ""
    gemini_model: str = ""
    api_key: str = ""
    frontend_origin: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings."""
    return Settings()

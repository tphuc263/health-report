from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "CTMEDTECH Health Report"
    app_env: str = "development"
    log_level: str = "INFO"
    database_url: str = (
        "postgresql+psycopg://postgres:postgres@db:5432/health_report"
    )
    ollama_enabled: bool = True
    ollama_base_url: str = "http://host.docker.internal:11434"
    ollama_model: str = "qwen2.5:7b"
    ollama_connect_timeout_seconds: float = 2.0
    ollama_read_timeout_seconds: float = 30.0
    ollama_seed: int = 42


@lru_cache
def get_settings() -> Settings:
    return Settings()

from collections.abc import Iterator

from fastapi.testclient import TestClient
import pytest

from app.core.config import get_settings
from app.main import app


@pytest.fixture(autouse=True)
def _disable_live_ollama_by_default(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep pytest fast and deterministic even when a local Ollama daemon is running."""
    monkeypatch.setenv("OLLAMA_ENABLED", "false")
    get_settings.cache_clear()
    try:
        yield
    finally:
        get_settings.cache_clear()


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client

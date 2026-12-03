import pytest

from startup_interviews_rag.config import Settings


@pytest.fixture
def no_dotenv(monkeypatch, tmp_path):
    """Runs `from_env` in an empty folder, so the project's .env is not read."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("QDRANT_URL", raising=False)
    return monkeypatch


def test_qdrant_url_comes_from_the_environment(no_dotenv):
    no_dotenv.setenv("QDRANT_URL", "http://qdrant:6333")
    assert Settings.from_env().qdrant_url == "http://qdrant:6333"


def test_qdrant_defaults_to_the_local_docker_compose_service(no_dotenv):
    settings = Settings.from_env()
    assert settings.qdrant_url == "http://localhost:6333"
    assert settings.qdrant_collection == "itnig_chunks"

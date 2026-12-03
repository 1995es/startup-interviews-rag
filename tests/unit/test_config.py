import pytest

from startup_interviews_rag.config import ConfigError, Settings


@pytest.fixture
def no_dotenv(monkeypatch, tmp_path):
    """Runs `from_env` in an empty folder, so the project's .env is not read."""
    monkeypatch.chdir(tmp_path)
    for var in (
        "QDRANT_URL",
        "ANSWER_MODEL",
        "ANSWER_EFFORT",
        "RETRIEVAL_K",
        "RATE_LIMIT_PER_MINUTE",
    ):
        monkeypatch.delenv(var, raising=False)
    return monkeypatch


def test_qdrant_url_comes_from_the_environment(no_dotenv):
    no_dotenv.setenv("QDRANT_URL", "http://qdrant:6333")
    assert Settings.from_env().qdrant_url == "http://qdrant:6333"


def test_qdrant_defaults_to_the_local_docker_compose_service(no_dotenv):
    settings = Settings.from_env()
    assert settings.qdrant_url == "http://localhost:6333"
    assert settings.qdrant_collection == "itnig_chunks"


def test_answer_settings_come_from_the_environment(no_dotenv):
    no_dotenv.setenv("ANSWER_MODEL", "claude-sonnet-5-5")
    no_dotenv.setenv("ANSWER_EFFORT", " Medium ")
    no_dotenv.setenv("RETRIEVAL_K", "12")
    settings = Settings.from_env()
    assert settings.answer_model == "claude-sonnet-5-5"
    assert settings.answer_effort == "medium"
    assert settings.retrieval_k == 12
    assert settings.rate_limit_per_minute == 5


@pytest.mark.parametrize("value", ["five", "0"])
def test_bad_integer_setting_raises(no_dotenv, value):
    no_dotenv.setenv("RATE_LIMIT_PER_MINUTE", value)
    with pytest.raises(ConfigError, match="RATE_LIMIT_PER_MINUTE"):
        Settings.from_env()

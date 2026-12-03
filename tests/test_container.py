import pytest

from fakes import FakeRecognizer
from startup_interviews_rag import container
from startup_interviews_rag.application.ports.transcription import TranscriptionOptions
from startup_interviews_rag.config import ConfigError, Settings
from startup_interviews_rag.infrastructure.llm.anthropic_provider import AnthropicProvider
from startup_interviews_rag.infrastructure.llm.openrouter_provider import OpenRouterProvider
from startup_interviews_rag.infrastructure.transcription.lazy_recognizer import LazyRecognizer


def test_provider_is_chosen_by_settings():
    llm = container.build_llm(Settings(anthropic_api_key="a"))
    assert isinstance(llm, AnthropicProvider) and llm.model == "claude-opus-5-5"

    llm = container.build_llm(
        Settings(llm_provider="openrouter", openrouter_api_key="o", llm_model="openai/gpt-x")
    )
    assert isinstance(llm, OpenRouterProvider) and llm.model == "openai/gpt-x"


def test_ingest_episode_gets_the_configured_provider():
    use_case = container.ingest_episode(Settings(llm_provider="openrouter", openrouter_api_key="o"))
    assert use_case._segment._llm.name == "openrouter"


@pytest.mark.parametrize(
    "settings",
    [
        Settings(),
        Settings(llm_provider="openrouter"),
        Settings(llm_provider="nope", anthropic_api_key="a"),
    ],
)
def test_bad_configuration_raises(settings):
    with pytest.raises(ConfigError):
        container.build_llm(settings)


def test_transcribe_video_does_not_load_whisperx_until_needed(monkeypatch):
    import sys

    module = "startup_interviews_rag.infrastructure.transcription.whisperx_recognizer"
    monkeypatch.delitem(sys.modules, module, raising=False)  # other tests import it
    container.transcribe_video(Settings())
    assert module not in sys.modules


def test_index_episode_does_not_load_flagembedding_until_needed(monkeypatch):
    import sys

    for module in [m for m in sys.modules if m.split(".")[0] == "FlagEmbedding"]:
        monkeypatch.delitem(sys.modules, module)  # another test may import it
    use_case = container.index_episode(Settings())
    assert "FlagEmbedding" not in sys.modules
    assert use_case._index._collection == "itnig_chunks"


def test_search_chunks_uses_the_configured_qdrant():
    use_case = container.search_chunks(Settings(qdrant_url="http://qdrant:6333"))
    assert use_case._index._url == "http://qdrant:6333"


def test_lazy_recognizer_builds_the_real_one_on_first_use_only():
    built = []

    def factory():
        built.append(1)
        return FakeRecognizer([])

    lazy = LazyRecognizer(factory)
    assert built == []
    lazy.recognize(None, TranscriptionOptions())
    lazy.recognize(None, TranscriptionOptions())
    assert built == [1]

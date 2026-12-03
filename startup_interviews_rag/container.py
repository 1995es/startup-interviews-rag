"""Composition root: the only place that picks concrete adapters and wires
them into the use cases. Interfaces (CLI now, API later) ask for a use case
here and never import infrastructure themselves.

Heavy adapters (WhisperX/torch, the LLM SDKs, BGE-M3, the Qdrant client)
are imported inside the factories, so building one use case does not load
the others' stacks.
"""

from startup_interviews_rag.application.ports.embedding import Embedder
from startup_interviews_rag.application.ports.llm import LLMProvider
from startup_interviews_rag.application.ports.transcription import SpeechRecognizer
from startup_interviews_rag.application.ports.vector_index import VectorIndex
from startup_interviews_rag.application.use_cases.build_chunks import BuildChunks
from startup_interviews_rag.application.use_cases.index_episode import IndexEpisode
from startup_interviews_rag.application.use_cases.ingest_episode import IngestEpisode
from startup_interviews_rag.application.use_cases.render_human_transcript import (
    RenderHumanTranscript,
)
from startup_interviews_rag.application.use_cases.search_chunks import SearchChunks
from startup_interviews_rag.application.use_cases.segment_episode import SegmentEpisode
from startup_interviews_rag.application.use_cases.transcribe_video import TranscribeVideo
from startup_interviews_rag.config import ConfigError, Settings
from startup_interviews_rag.infrastructure.persistence.json_repositories import (
    FileNumberedTranscriptRepository,
    JsonChunkRepository,
    JsonMetadataRepository,
    JsonSegmentationRepository,
    JsonTranscriptRepository,
)

LLM_PROVIDERS = ("anthropic", "openrouter")


def _require(value: str | None, var: str) -> str:
    if not value:
        raise ConfigError(f"{var} is not set (add it to .env).")
    return value


def build_llm(settings: Settings) -> LLMProvider:
    provider = settings.llm_provider
    if provider == "anthropic":
        from startup_interviews_rag.infrastructure.llm.anthropic_provider import (
            DEFAULT_MODEL,
            AnthropicProvider,
        )

        return AnthropicProvider(
            _require(settings.anthropic_api_key, "ANTHROPIC_API_KEY"),
            settings.llm_model or DEFAULT_MODEL,
        )
    if provider == "openrouter":
        from startup_interviews_rag.infrastructure.llm.openrouter_provider import (
            DEFAULT_MODEL,
            OpenRouterProvider,
        )

        return OpenRouterProvider(
            _require(settings.openrouter_api_key, "OPENROUTER_API_KEY"),
            settings.llm_model or DEFAULT_MODEL,
        )
    raise ConfigError(
        f"unknown LLM provider '{provider}' (expected one of: {', '.join(LLM_PROVIDERS)})."
    )


def render_human_transcript(settings: Settings) -> RenderHumanTranscript:
    return RenderHumanTranscript(JsonTranscriptRepository(settings.transcripts_dir))


def _whisperx(settings: Settings) -> SpeechRecognizer:
    from startup_interviews_rag.infrastructure.transcription.whisperx_recognizer import (
        WhisperXRecognizer,
    )

    return WhisperXRecognizer(hf_token=settings.hf_token)


def transcribe_video(settings: Settings) -> TranscribeVideo:
    from startup_interviews_rag.infrastructure.audio.ytdlp_audio_source import YtDlpAudioSource
    from startup_interviews_rag.infrastructure.metadata.ytdlp_metadata_source import (
        YtDlpMetadataSource,
    )
    from startup_interviews_rag.infrastructure.transcription.lazy_recognizer import LazyRecognizer

    return TranscribeVideo(
        metadata_source=YtDlpMetadataSource(),
        metadata=JsonMetadataRepository(settings.meta_dir),
        audio=YtDlpAudioSource(settings.audio_dir),
        # WhisperX is only imported if there is something to transcribe
        recognizer=LazyRecognizer(lambda: _whisperx(settings)),
        transcripts=JsonTranscriptRepository(settings.transcripts_dir),
    )


def ingest_episode(settings: Settings) -> IngestEpisode:
    return IngestEpisode(
        segment=SegmentEpisode(
            llm=build_llm(settings),
            metadata=JsonMetadataRepository(settings.meta_dir),
            transcripts=JsonTranscriptRepository(settings.transcripts_dir),
            numbered_transcripts=FileNumberedTranscriptRepository(
                settings.numbered_transcripts_dir
            ),
            segments=JsonSegmentationRepository(settings.segments_dir),
        ),
        build_chunks=BuildChunks(JsonChunkRepository(settings.chunks_dir)),
    )


def _embedder() -> Embedder:
    # The adapter module does not import FlagEmbedding. `load_model` does,
    # on the first `embed` call.
    from startup_interviews_rag.infrastructure.embedding.bge_m3_embedder import (
        BgeM3Embedder,
        load_model,
    )

    return BgeM3Embedder(load_model)


def _vector_index(settings: Settings) -> VectorIndex:
    from qdrant_client import QdrantClient

    from startup_interviews_rag.infrastructure.vector_index.qdrant_index import (
        QdrantVectorIndex,
    )

    # No version check: it sends a request when the client is built, and
    # docker-compose.yml already pins a server version that this client supports.
    client = QdrantClient(url=settings.qdrant_url, check_compatibility=False)
    return QdrantVectorIndex(client, settings.qdrant_collection, settings.qdrant_url)


def index_episode(settings: Settings) -> IndexEpisode:
    return IndexEpisode(
        chunks=JsonChunkRepository(settings.chunks_dir),
        embedder=_embedder(),
        index=_vector_index(settings),
    )


def search_chunks(settings: Settings) -> SearchChunks:
    return SearchChunks(embedder=_embedder(), index=_vector_index(settings))

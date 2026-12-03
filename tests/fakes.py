"""In-memory adapters for the ports: what dependency injection buys in tests."""

from collections.abc import Iterator
from pathlib import Path

from startup_interviews_rag.application.ports.audio import AudioSource
from startup_interviews_rag.application.ports.embedding import Embedder
from startup_interviews_rag.application.ports.llm import (
    LLMError,
    LLMProvider,
    StructuredRequest,
    StructuredResponse,
    TextRequest,
    TokenUsage,
)
from startup_interviews_rag.application.ports.metadata import VideoMetadataSource
from startup_interviews_rag.application.ports.repositories import (
    ChunkRepository,
    MetadataRepository,
    NumberedTranscriptRepository,
    SegmentationRepository,
    TranscriptRepository,
)
from startup_interviews_rag.application.ports.transcription import (
    SpeechRecognizer,
    TranscriptionOptions,
)
from startup_interviews_rag.application.ports.vector_index import SearchHit, VectorIndex
from startup_interviews_rag.domain.indexing import Embedding, Point, SparseVector
from startup_interviews_rag.domain.numbering import NumberedTranscript
from startup_interviews_rag.domain.transcript import TranscriptSegment, Turn
from startup_interviews_rag.domain.video import VideoMeta, video_id


class FakeLLMProvider(LLMProvider):
    """Answers with `data`, or with each of a list of responses in turn
    (the last one repeats). An exception in that list is raised on its call.

    `stream_text` yields `deltas`, then raises `stream_error` when it is set.
    `stream_closed` turns True when the caller closes the iterator early."""

    def __init__(
        self,
        data: dict | list[dict | Exception] | None = None,
        model: str = "fake-model",
        error: str | None = None,
        deltas: list[str] | None = None,
        stream_error: Exception | None = None,
    ) -> None:
        data = data or {"speakers": [], "units": [], "glossary": [], "episode_summary": ""}
        self._responses = data if isinstance(data, list) else [data]
        self._model = model
        self._error = error
        self._deltas = deltas if deltas is not None else ["Ho", "la"]
        self._stream_error = stream_error
        self.requests: list[StructuredRequest] = []
        self.text_requests: list[TextRequest] = []
        self.stream_closed = False

    @property
    def name(self) -> str:
        return "fake"

    @property
    def model(self) -> str:
        return self._model

    def generate_structured(self, request: StructuredRequest) -> StructuredResponse:
        self.requests.append(request)
        if self._error:
            raise LLMError(self._error)
        data = self._responses[min(len(self.requests), len(self._responses)) - 1]
        if isinstance(data, Exception):
            raise data
        return StructuredResponse(
            data=data,
            model=self._model,
            served_by=self._model,
            request_id="req_1",
            usage=TokenUsage(100, 20, 5, 0),
        )

    def stream_text(self, request: TextRequest) -> Iterator[str]:
        self.text_requests.append(request)
        try:
            yield from self._deltas
        except GeneratorExit:
            self.stream_closed = True
            raise
        if self._stream_error:
            raise self._stream_error


class MemoryNumberedTranscriptRepository(NumberedTranscriptRepository):
    def __init__(self, *transcripts: NumberedTranscript) -> None:
        self.items = {t.video_id: t for t in transcripts}

    def save(self, numbered: NumberedTranscript) -> str:
        self.items[numbered.video_id] = numbered
        return f"memory://{numbered.video_id}"


class MemorySegmentationRepository(SegmentationRepository):
    def __init__(self) -> None:
        self.items: dict[str, dict] = {}

    def get(self, video_id: str) -> dict | None:
        return self.items.get(video_id)

    def save(self, video_id: str, record: dict) -> str:
        self.items[video_id] = record
        return f"memory://{video_id}"


class MemoryChunkRepository(ChunkRepository):
    def __init__(self) -> None:
        self.items: dict[str, dict] = {}

    def get(self, video_id: str) -> dict | None:
        return self.items.get(video_id)

    def save(self, video_id: str, document: dict) -> str:
        self.items[video_id] = document
        return f"memory://{video_id}"

    def delete(self, video_id: str) -> None:
        self.items.pop(video_id, None)

    def list_ids(self) -> list[str]:
        return sorted(self.items)


class FakeEmbedder(Embedder):
    """Deterministic vectors: the dense vector repeats the text length, and
    the sparse vector has one entry, the text length. Records each call."""

    def __init__(self, dimension: int = 4) -> None:
        self._dimension = dimension
        self.calls: list[list[str]] = []

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed(self, texts: list[str]) -> list[Embedding]:
        self.calls.append(list(texts))
        return [
            Embedding([float(len(t))] * self._dimension, SparseVector([len(t)], [1.0]))
            for t in texts
        ]


class MemoryVectorIndex(VectorIndex):
    """Points by ID; an episode is the points whose payload has its
    `video_id`, as in Qdrant. `search` returns `hits` and records the query."""

    def __init__(self, hits: list[SearchHit] | None = None) -> None:
        self.points: dict[str, Point] = {}
        self.ensured: list[int] = []
        self.searches: list[tuple[Embedding, int]] = []
        self._hits = hits or []

    def ensure_collection(self, dimension: int) -> None:
        self.ensured.append(dimension)

    def replace_episode(self, video_id: str, points: list[Point]) -> None:
        self.delete_episode(video_id)
        self.points.update((p.id, p) for p in points)

    def delete_episode(self, video_id: str) -> None:
        self.points = {
            id_: p for id_, p in self.points.items() if p.payload["video_id"] != video_id
        }

    def search(self, query: Embedding, limit: int) -> list[SearchHit]:
        self.searches.append((query, limit))
        return self._hits[:limit]

    def episode(self, video_id: str) -> dict[str, Point]:
        return {id_: p for id_, p in self.points.items() if p.payload["video_id"] == video_id}


class FakeMetadataSource(VideoMetadataSource):
    def __init__(self) -> None:
        self.calls: list[str] = []

    def fetch(self, url: str) -> VideoMeta:
        self.calls.append(url)
        return VideoMeta(id=video_id(url) or "unknown", title="Fake title")


class MemoryMetadataRepository(MetadataRepository):
    def __init__(self, *metas: VideoMeta) -> None:
        self.items = {m.id: m for m in metas}

    def get(self, video_id: str) -> VideoMeta | None:
        return self.items.get(video_id)

    def save(self, meta: VideoMeta) -> str:
        self.items[meta.id] = meta
        return f"memory://{meta.id}"


class FakeAudioSource(AudioSource):
    def __init__(self) -> None:
        self.calls: list[str] = []

    def fetch(self, url: str) -> Path:
        self.calls.append(url)
        return Path(f"audio/{video_id(url)}.wav")


class FakeRecognizer(SpeechRecognizer):
    def __init__(self, segments: list[TranscriptSegment]) -> None:
        self._segments = segments
        self.calls: list[tuple[Path, TranscriptionOptions]] = []

    def recognize(self, audio: Path, options: TranscriptionOptions) -> list[TranscriptSegment]:
        self.calls.append((audio, options))
        return self._segments


class MemoryTranscriptRepository(TranscriptRepository):
    def __init__(self, **transcripts: list[Turn]) -> None:
        self.items = dict(transcripts)

    def get(self, key: str) -> list[Turn] | None:
        return self.items.get(key)

    def save(self, key: str, turns: list[Turn]) -> str:
        self.items[key] = turns
        return f"memory://{key}"

    def list_ids(self) -> list[str]:
        return sorted(self.items)

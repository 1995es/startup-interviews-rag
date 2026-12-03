import logging
from dataclasses import dataclass
from typing import Literal

from startup_interviews_rag.application.ports.embedding import Embedder
from startup_interviews_rag.application.ports.repositories import ChunkRepository
from startup_interviews_rag.application.ports.vector_index import VectorIndex
from startup_interviews_rag.domain.indexing import embedding_texts, episode_points

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class IndexResult:
    """What happened to one episode: `indexed` as `points` points, of which
    `without_questions` have no questions vector, or `missing` because it
    has no chunks file."""

    video_id: str
    status: Literal["indexed", "missing"]
    points: int = 0
    without_questions: int = 0


class IndexEpisode:
    """Stage 3 of the pipeline (docs/indexing.md): chunks -> searchable
    points. Step 3.1 embeds every chunk and question of the episode in one
    call. Step 3.2 replaces the points of the episode in the collection.

    A rerun gives the same state: the episode loses all its earlier points
    first, so chunks from older cuts do not stay. An episode with no chunks
    file loses its points too, so the index never serves chunks that the
    ingestion deleted.

    Call `prepare()` once for each run, before the first `execute()`."""

    def __init__(self, chunks: ChunkRepository, embedder: Embedder, index: VectorIndex) -> None:
        self._chunks = chunks
        self._embedder = embedder
        self._index = index

    def episodes(self) -> list[str]:
        return self._chunks.list_ids()

    def prepare(self) -> None:
        """Creates the collection when it does not exist. The dimension is a
        constant of the embedder, so the model does not load."""
        self._index.ensure_collection(self._embedder.dimension)

    def execute(self, video_id: str) -> IndexResult:
        document = self._chunks.get(video_id)
        if document is None:
            self._index.delete_episode(video_id)
            log.info(f"{video_id}: no chunks file, its points are deleted")
            return IndexResult(video_id, "missing")

        chunks = document["chunks"]
        texts = embedding_texts(document)
        points = episode_points(document, self._embedder.embed(texts)) if chunks else []
        self._index.replace_episode(video_id, points)
        without_questions = sum(1 for c in chunks if not c["questions"])
        log.info(
            f"{video_id}: {len(points)} points indexed "
            f"({without_questions} without questions, {len(texts)} texts embedded)"
        )
        return IndexResult(video_id, "indexed", len(points), without_questions)

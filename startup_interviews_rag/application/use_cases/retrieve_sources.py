import threading

from startup_interviews_rag.application.ports.embedding import Embedder
from startup_interviews_rag.application.ports.vector_index import VectorIndex
from startup_interviews_rag.domain.answering import Source, source_from_hit

DEFAULT_K = 8
WARM_UP_TEXT = "primeros clientes"  # Spanish data: "first customers"


class RetrieveSources:
    """Step 4.2 of docs/answering.md: embeds the query once and gives the
    best chunks as numbered sources, best first. The index fuses the three
    vectors with RRF.

    One embedding runs at a time: the API threads share one model."""

    def __init__(self, embedder: Embedder, index: VectorIndex, k: int = DEFAULT_K) -> None:
        self._embedder = embedder
        self._index = index
        self._k = k
        self._lock = threading.Lock()

    def execute(self, query: str) -> list[Source]:
        with self._lock:
            [embedding] = self._embedder.embed([query])
        hits = self._index.search(embedding, self._k)
        return [source_from_hit(n, hit.id, hit.payload) for n, hit in enumerate(hits, start=1)]

    def warm_up(self) -> None:
        """Embeds one short text, so the model loads before the first question."""
        with self._lock:
            self._embedder.embed([WARM_UP_TEXT])

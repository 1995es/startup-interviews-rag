from startup_interviews_rag.application.ports.embedding import Embedder
from startup_interviews_rag.application.ports.vector_index import SearchHit, VectorIndex


class SearchChunks:
    """A check query on the collection: embeds the query once and returns
    the best chunks. The index fuses the three vectors with RRF.

    It only shows that the load works. Stage 4 owns the real retrieval."""

    def __init__(self, embedder: Embedder, index: VectorIndex) -> None:
        self._embedder = embedder
        self._index = index

    def execute(self, query: str, limit: int = 5) -> list[SearchHit]:
        [embedding] = self._embedder.embed([query])
        return self._index.search(embedding, limit)

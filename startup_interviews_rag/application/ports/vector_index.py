"""Vector index port (step 3.2 of docs/indexing.md). Use cases depend on
`VectorIndex` only; the composition root picks the store."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from startup_interviews_rag.domain.errors import StartupInterviewsRagError
from startup_interviews_rag.domain.indexing import Embedding, Point


class VectorIndexError(StartupInterviewsRagError):
    """The store is not reachable or refused a request. Adapters translate
    their client exceptions into it."""


@dataclass(frozen=True)
class SearchHit:
    id: str
    score: float
    payload: dict


class VectorIndex(ABC):
    """The collection that holds the points of every episode."""

    @abstractmethod
    def ensure_collection(self, dimension: int) -> None:
        """Creates the collection when it does not exist. An existing
        collection and its points stay as they are."""

    @abstractmethod
    def replace_episode(self, video_id: str, points: list[Point]) -> None:
        """Deletes every point of the episode, then stores `points`."""

    @abstractmethod
    def delete_episode(self, video_id: str) -> None:
        """Deletes every point of the episode. Does nothing when there is none."""

    @abstractmethod
    def search(self, query: Embedding, limit: int) -> list[SearchHit]:
        """The best `limit` points for the query, best first."""

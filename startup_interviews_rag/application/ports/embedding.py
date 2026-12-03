"""Embedding port (step 3.1 of docs/indexing.md). Use cases depend on
`Embedder` only; the composition root picks the model."""

from abc import ABC, abstractmethod

from startup_interviews_rag.domain.errors import StartupInterviewsRagError
from startup_interviews_rag.domain.indexing import Embedding


class EmbeddingError(StartupInterviewsRagError):
    """The model did not load or did not encode. Adapters translate their
    library exceptions into it."""


class Embedder(ABC):
    """A model that turns each text into one dense vector and one sparse
    vector."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        """The length of a dense vector. Reading it does not load the model."""

    @abstractmethod
    def embed(self, texts: list[str]) -> list[Embedding]:
        """One embedding for each text, in the same order. Raises
        EmbeddingError on any failure."""

"""Storage ports, one per pipeline artefact. Every `save` returns where the
artefact ended up, for logging."""

from abc import ABC, abstractmethod

from startup_interviews_rag.domain.errors import StartupInterviewsRagError
from startup_interviews_rag.domain.numbering import NumberedTranscript
from startup_interviews_rag.domain.transcript import Turn
from startup_interviews_rag.domain.video import VideoMeta


class StorageError(StartupInterviewsRagError):
    pass


class TranscriptRepository(ABC):
    """Speaker turns of one video (transcripts/<id>.json)."""

    @abstractmethod
    def get(self, key: str) -> list[Turn] | None: ...

    @abstractmethod
    def save(self, key: str, turns: list[Turn]) -> str: ...

    @abstractmethod
    def list_ids(self) -> list[str]: ...


class MetadataRepository(ABC):
    """Video metadata (meta/<id>.json)."""

    @abstractmethod
    def get(self, video_id: str) -> VideoMeta | None: ...

    @abstractmethod
    def save(self, meta: VideoMeta) -> str: ...


class NumberedTranscriptRepository(ABC):
    """Numbered transcript, written for inspection: the prompt as sent
    (numbered_transcripts/<id>.txt) and every ID with its text (.json)."""

    @abstractmethod
    def save(self, numbered: NumberedTranscript) -> str: ...


class SegmentationRepository(ABC):
    """LLM segmentation records with their cache metadata (segments/<id>.json)."""

    @abstractmethod
    def get(self, video_id: str) -> dict | None: ...

    @abstractmethod
    def save(self, video_id: str, record: dict) -> str: ...


class ChunkRepository(ABC):
    """Chunks of one episode, ready to embed (chunks/<id>.json)."""

    @abstractmethod
    def get(self, video_id: str) -> dict | None: ...

    @abstractmethod
    def save(self, video_id: str, document: dict) -> str: ...

    @abstractmethod
    def delete(self, video_id: str) -> None:
        """Does nothing when there is nothing stored."""

    @abstractmethod
    def list_ids(self) -> list[str]: ...

import logging
from dataclasses import dataclass, field
from typing import Literal

from startup_interviews_rag.application.ports.repositories import ChunkRepository
from startup_interviews_rag.application.use_cases.segment_episode import Segmentation
from startup_interviews_rag.domain.chunks import chunk_episode, video_link

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChunkResult:
    """What happened to one episode: `chunked` into `chunks` chunks, or
    skipped because its segmentation is `invalid`."""

    video_id: str
    status: Literal["chunked", "invalid"]
    chunks: int = 0
    errors: list[str] = field(default_factory=list)


class BuildChunks:
    """Steps 2.4 to 2.6 of docs/llm-ingestion.md: cut a validated segmentation
    into chunks with timestamps and a contextual header, and save them to be
    embedded. Deterministic and cheap, so it is regenerated on every run.

    A segmentation with validation errors (it failed the retry) is not cut:
    the episode loses any chunks saved earlier, so nothing downstream reads
    chunks cut from an older segmentation or numbering."""

    def __init__(self, chunks: ChunkRepository) -> None:
        self._chunks = chunks

    def execute(self, segmentation: Segmentation) -> ChunkResult:
        numbered, record = segmentation.numbered, segmentation.record
        video_id = numbered.video_id
        errors = record["validation_errors"]
        if errors:
            self._chunks.delete(video_id)
            log.info(f"{video_id}: no chunks, the segmentation does not validate")
            return ChunkResult(video_id, "invalid", errors=errors)

        response = record["response"]
        chunks = chunk_episode(numbered, response)
        meta = numbered.meta
        location = self._chunks.save(
            video_id,
            {
                "video_id": video_id,
                "segmentation": {
                    "provider": record.get("provider"),
                    "model": record.get("model"),
                    "prompt_version": record.get("prompt_version"),
                },
                "episode": {
                    "title": meta.title,
                    "published": meta.published,
                    "url": video_link(meta, video_id, None),
                    "episode_summary": response["episode_summary"],
                },
                "chunks": [c.to_dict() for c in chunks],
            },
        )
        log.info(f"{video_id}: {len(chunks)} chunks -> {location}")
        return ChunkResult(video_id, "chunked", len(chunks))

    def discard(self, video_id: str) -> None:
        """Deletes the episode's chunks, for when there is no segmentation to
        cut them from: the ones on disk may come from an older transcript."""
        self._chunks.delete(video_id)

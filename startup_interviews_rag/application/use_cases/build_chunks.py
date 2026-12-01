import logging
from dataclasses import dataclass, field
from typing import Literal

from startup_interviews_rag.application.ports.repositories import (
    ChunkRepository,
    LLMInputRepository,
    SegmentationRepository,
    StorageError,
)
from startup_interviews_rag.domain.chunks import chunk_episode, video_link
from startup_interviews_rag.domain.validation import validate_segmentation

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChunkResult:
    """What happened to one episode: `chunked` into `chunks` chunks, or
    skipped because its segmentation is a `fallback` or is `invalid`."""

    video_id: str
    status: Literal["chunked", "fallback", "invalid"]
    chunks: int = 0
    errors: list[str] = field(default_factory=list)


class BuildChunks:
    """Steps 4-6 of docs/llm-ingestion.md: cut each validated segmentation
    into chunks with timestamps and a contextual header, and save them to be
    embedded. Deterministic and cheap, so it is regenerated on every run.

    The segmentation is validated again against the current numbered input
    before cutting, since cutting relies on the ranges being valid,
    contiguous and in order. An episode that fell back to the deterministic
    ingestion, or that no longer validates, is skipped and loses any chunks
    saved earlier, so nothing downstream reads chunks cut from an older
    segmentation or numbering."""

    def __init__(
        self,
        llm_inputs: LLMInputRepository,
        segments: SegmentationRepository,
        chunks: ChunkRepository,
    ) -> None:
        self._llm_inputs = llm_inputs
        self._segments = segments
        self._chunks = chunks

    def episodes(self) -> list[str]:
        return self._segments.list_ids()

    def execute(self, video_id: str) -> ChunkResult:
        record = self._segments.get(video_id)
        if record is None:
            raise StorageError(f"no segmentation for {video_id} (run segment.py first).")
        llm_input = self._llm_inputs.get(video_id)
        if llm_input is None:
            raise StorageError(f"no LLM input for {video_id} (run prepare.py first).")

        if record.get("segmenter") == "deterministic":
            self._chunks.delete(video_id)
            log.info(
                f"{video_id}: skipped, the segmentation fell back to the deterministic "
                "ingestion (not implemented yet)"
            )
            return ChunkResult(video_id, "fallback")

        response = record["response"]
        errors = validate_segmentation(response, llm_input)
        if errors:
            self._chunks.delete(video_id)
            log.info(f"{video_id}: skipped, the segmentation does not validate:")
            for error in errors:
                log.info(f"  - {error}")
            return ChunkResult(video_id, "invalid", errors=errors)

        chunks = chunk_episode(llm_input, response)
        meta = llm_input.meta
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

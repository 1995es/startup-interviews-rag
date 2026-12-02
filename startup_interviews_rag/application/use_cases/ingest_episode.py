from startup_interviews_rag.application.ports.llm import DEFAULT_EFFORT, Effort
from startup_interviews_rag.application.use_cases.build_chunks import BuildChunks, ChunkResult
from startup_interviews_rag.application.use_cases.segment_episode import SegmentEpisode
from startup_interviews_rag.domain.errors import StartupInterviewsRagError
from startup_interviews_rag.domain.numbering import DEFAULT_MAX_TURN_WORDS


class IngestEpisode:
    """Stage 2 of the pipeline (docs/llm-ingestion.md): transcript -> chunks.

    Runs SegmentEpisode (steps 2.1 to 2.3: numbering, LLM call, validation)
    and then BuildChunks (steps 2.4 to 2.6: cutting, timestamps, header) on
    the numbered transcript and segmentation the first one returns.
    The segmentation is cached, so running it again only calls the LLM when
    the cache key changed or `force` is set; the chunks are always rebuilt.

    If segmenting raises (the LLM call or the retry fails, a file is
    missing), the episode loses any chunks saved earlier before the error
    propagates: the run that would have checked them against the current
    numbered transcript never got that far, and they may have been cut from
    an older transcript. Like an invalid segmentation, no chunks is
    preferred over stale ones; the next successful run rebuilds them."""

    def __init__(self, segment: SegmentEpisode, build_chunks: BuildChunks) -> None:
        self._segment = segment
        self._build_chunks = build_chunks

    def episodes(self) -> list[str]:
        return self._segment.episodes()

    def execute(
        self,
        video_id: str,
        effort: Effort = DEFAULT_EFFORT,
        force: bool = False,
        max_turn_words: int = DEFAULT_MAX_TURN_WORDS,
    ) -> ChunkResult:
        try:
            segmentation = self._segment.execute(
                video_id, effort=effort, force=force, max_turn_words=max_turn_words
            )
        except StartupInterviewsRagError:
            self._build_chunks.discard(video_id)
            raise
        return self._build_chunks.execute(segmentation)

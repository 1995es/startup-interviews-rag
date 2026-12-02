import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime

from startup_interviews_rag.application.ports.llm import (
    DEFAULT_EFFORT,
    Effort,
    LLMProvider,
    StructuredRequest,
)
from startup_interviews_rag.application.ports.repositories import (
    MetadataRepository,
    NumberedTranscriptRepository,
    SegmentationRepository,
    StorageError,
    TranscriptRepository,
)
from startup_interviews_rag.domain.numbering import (
    DEFAULT_MAX_TURN_WORDS,
    NumberedTranscript,
    number_transcript,
)
from startup_interviews_rag.domain.segmentation import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    output_schema,
    retry_feedback,
)
from startup_interviews_rag.domain.validation import validate_segmentation

log = logging.getLogger(__name__)

MAX_TOKENS = 64_000


@dataclass(frozen=True)
class Segmentation:
    """The numbered transcript of an episode and its validated
    segments/<id>.json record: what BuildChunks cuts from. The record's
    `validation_errors` is empty when the segmentation can be cut."""

    numbered: NumberedTranscript
    record: dict


class SegmentEpisode:
    """Steps 2.1 to 2.3 of docs/llm-ingestion.md: number the transcript, make one
    LLM call per episode that returns where to cut it and the metadata of
    each unit, then validate that response deterministically.

    The numbered transcript (turn IDs, and sentence IDs for turns longer
    than `max_turn_words`) is rebuilt from the transcript and the metadata
    on every run, since it takes milliseconds, and saved to
    numbered_transcripts/ for inspection.

    A response that fails validation is retried once, with the errors and
    the previous response appended to the prompt. If the retry fails too, the
    record keeps its `validation_errors`, the LLM is not called again until
    `force`, and BuildChunks gives the episode no chunks.

    The record is cached with `model`, `prompt_version` and `max_turn_words`:
    if all three match, the LLM is not called again (unless a failed first
    attempt still has its retry pending). Bumping PROMPT_VERSION, switching
    model (or provider, whose model ids differ) or changing `max_turn_words`,
    which changes the IDs the LLM can cut at, invalidates it. Records written
    before `max_turn_words` was stored count as the default. A transcript
    redone since the segmentation is caught by validation, not by the key."""

    def __init__(
        self,
        llm: LLMProvider,
        metadata: MetadataRepository,
        transcripts: TranscriptRepository,
        numbered_transcripts: NumberedTranscriptRepository,
        segments: SegmentationRepository,
    ) -> None:
        self._llm = llm
        self._metadata = metadata
        self._transcripts = transcripts
        self._numbered_transcripts = numbered_transcripts
        self._segments = segments

    def episodes(self) -> list[str]:
        return self._transcripts.list_ids()

    def execute(
        self,
        video_id: str,
        effort: Effort = DEFAULT_EFFORT,
        force: bool = False,
        max_turn_words: int = DEFAULT_MAX_TURN_WORDS,
    ) -> Segmentation:
        numbered = self._number(video_id, max_turn_words)

        record = None if force else self._cached(video_id, max_turn_words)
        if record is None:
            record = self._call(numbered, effort, max_turn_words)
        else:
            log.info(f"{video_id}: cached ({PROMPT_VERSION}, {self._llm.model}), skipping LLM call")

        errors = validate_segmentation(record["response"], numbered)
        if errors and record["attempt"] == 1:
            _log_errors(f"{video_id}: validation failed, retrying once", errors)
            record = self._call(numbered, effort, max_turn_words, errors, record["response"])
            errors = validate_segmentation(record["response"], numbered)

        validated = {**record, "validation_errors": errors}
        if validated != record:
            self._segments.save(video_id, validated)
        if errors:
            _log_errors(f"{video_id}: validation failed after the retry", errors)
        return Segmentation(numbered, validated)

    def _number(self, video_id: str, max_turn_words: int) -> NumberedTranscript:
        """Step 2.1: numbered turns and sentences, saved to numbered_transcripts/."""
        turns = self._transcripts.get(video_id)
        if turns is None:
            raise StorageError(f"no transcript for {video_id} (run transcribe.py first).")
        meta = self._metadata.get(video_id)
        if meta is None:
            raise StorageError(f"no metadata for {video_id} (run transcribe.py first).")

        numbered = number_transcript(meta, turns, max_turn_words)
        location = self._numbered_transcripts.save(numbered)
        log.info(
            f"{video_id}: {len(turns)} turns ({numbered.split_turns} split into sentences), "
            f"{len(numbered.units)} IDs, ~{len(numbered.prompt) // 4} tokens -> {location}"
        )
        return numbered

    def _call(
        self,
        numbered: NumberedTranscript,
        effort: Effort,
        max_turn_words: int,
        errors: list[str] | None = None,
        previous: dict | None = None,
    ) -> dict:
        """One LLM call. The record is saved right away, so a paid response
        survives a failure later on."""
        video_id = numbered.video_id
        labels = numbered.speaker_labels
        log.info(
            f"{video_id}: calling {self._llm.name}/{self._llm.model} "
            f"({len(numbered.units)} IDs, {len(labels)} speakers, "
            f"effort={effort}{', retry' if errors else ''}) ..."
        )
        t0 = time.monotonic()
        response = self._llm.generate_structured(
            StructuredRequest(
                system=SYSTEM_PROMPT,
                prompt=numbered.prompt,
                schema=output_schema(labels),
                schema_name="episode_segmentation",
                suffix=retry_feedback(errors, previous) if errors else None,
                effort=effort,
                max_tokens=MAX_TOKENS,
            )
        )

        record = {
            "video_id": video_id,
            "provider": self._llm.name,
            "model": self._llm.model,
            "served_by": response.served_by,
            "prompt_version": PROMPT_VERSION,
            "max_turn_words": max_turn_words,
            "created": datetime.now(UTC).isoformat(timespec="seconds"),
            "attempt": 2 if errors else 1,
            "request_id": response.request_id,
            "usage": response.usage.to_dict(),
            "response": response.data,
        }
        if errors:
            record["first_attempt_errors"] = errors
        location = self._segments.save(video_id, record)

        usage = response.usage
        fallback = (
            f", served by {response.served_by}" if response.served_by != response.model else ""
        )
        log.info(
            f"{video_id}: {len(response.data['units'])} units in "
            f"{time.monotonic() - t0:.0f} s ({usage.input_tokens} in + "
            f"{usage.cache_read_input_tokens} cached, {usage.output_tokens} out"
            f"{fallback}) -> {location}"
        )
        return record

    def _cached(self, video_id: str, max_turn_words: int) -> dict | None:
        record = self._segments.get(video_id)
        if record is None:
            return None
        ok = (
            record.get("model") == self._llm.model
            and record.get("prompt_version") == PROMPT_VERSION
            and record.get("max_turn_words", DEFAULT_MAX_TURN_WORDS) == max_turn_words
        )
        return record if ok else None


def _log_errors(message: str, errors: list[str]) -> None:
    log.info(f"{message}:")
    for error in errors:
        log.info(f"  - {error}")

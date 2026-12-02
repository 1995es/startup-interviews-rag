from dataclasses import dataclass

from startup_interviews_rag.application.ports.repositories import StorageError, TranscriptRepository
from startup_interviews_rag.domain.human_transcript import (
    UNKNOWN_SPEAKER,
    HumanTranscriptOptions,
    clean_turns,
    to_markdown,
)


@dataclass(frozen=True)
class HumanTranscript:
    markdown: str
    turns: int
    has_speakers: bool  # False when the transcript was not diarized


class RenderHumanTranscript:
    """Stored transcript -> Markdown. Writing it out is up to the
    caller (a file for the CLI, a response body for an API)."""

    def __init__(self, transcripts: TranscriptRepository) -> None:
        self._transcripts = transcripts

    def execute(self, key: str, options: HumanTranscriptOptions) -> HumanTranscript:
        stored = self._transcripts.get(key)
        if stored is None:
            raise StorageError(f"transcript '{key}' not found.")
        turns = clean_turns(stored)
        if not turns:
            raise StorageError(f"transcript '{key}' has no turns with text.")
        return HumanTranscript(
            markdown=to_markdown(turns, options),
            turns=len(turns),
            has_speakers=any(t.speaker != UNKNOWN_SPEAKER for t in turns),
        )

import logging

from startup_interviews_rag.application.ports.audio import AudioSource
from startup_interviews_rag.application.ports.metadata import VideoMetadataSource
from startup_interviews_rag.application.ports.repositories import (
    MetadataRepository,
    TranscriptRepository,
)
from startup_interviews_rag.application.ports.transcription import (
    SpeechRecognizer,
    TranscriptionError,
    TranscriptionOptions,
)
from startup_interviews_rag.domain.turns import build_turns
from startup_interviews_rag.domain.video import VideoMeta, video_id

log = logging.getLogger(__name__)


class TranscribeVideo:
    """Video URL -> metadata + speaker-attributed transcript. Knows nothing
    about what reads the transcript afterwards (LLM segmentation, the
    human-readable script, the deterministic ingestion).

    Steps of `execute()`, numbered as in docs/transcription.md:

    1.1 Metadata: `MetadataRepository` (meta/<id>.json) or, if missing,
        `VideoMetadataSource.fetch` without downloading the video.
    Transcript: `TranscriptRepository` (transcripts/<id>.json) or, if missing:
    1.2 `AudioSource.fetch` turns the URL into a 16 kHz mono wav on disk.
    1.3 `SpeechRecognizer.recognize` returns segments with word timings
    1.4 and, when diarization is available, a speaker per word.
    1.5 `build_turns` regroups the words into speaker turns: it cuts at the
        word where the speaker changes, merges runs shorter than
        `options.min_words` into a neighbour and moves each cut to the
        nearest sentence end. Without word timings it keeps one turn per
        segment. Times are rounded to milliseconds, and the turns are saved
        under the video id.

    Stored metadata and transcript are reused (no network, no speech models)
    unless `force` is set. Raises AudioError if the audio cannot be obtained,
    and TranscriptionError if recognition fails or produces no text."""

    def __init__(
        self,
        metadata_source: VideoMetadataSource,
        metadata: MetadataRepository,
        audio: AudioSource,
        recognizer: SpeechRecognizer,
        transcripts: TranscriptRepository,
    ) -> None:
        self._metadata_source = metadata_source
        self._metadata = metadata
        self._audio = audio
        self._recognizer = recognizer
        self._transcripts = transcripts

    def execute(self, url: str, options: TranscriptionOptions, force: bool = False) -> None:
        meta = self._meta(url, force)

        turns = None if force else self._transcripts.get(meta.id)
        if turns is not None:
            log.info(f"Reusing transcript {meta.id}: {len(turns)} turns (--force to redo it)")
        else:
            self._transcribe(url, meta.id, options)

    def _meta(self, url: str, force: bool) -> VideoMeta:
        vid = video_id(url)
        meta = self._metadata.get(vid) if vid and not force else None
        if meta is not None:
            log.info(f"Reusing metadata {vid} (--force to redo it)")
            return meta
        log.info("Fetching video metadata ...")
        meta = self._metadata_source.fetch(url)
        self._metadata.save(meta)
        return meta

    def _transcribe(self, url: str, key: str, options: TranscriptionOptions) -> None:
        audio_path = self._audio.fetch(url)
        segments = self._recognizer.recognize(audio_path, options)

        turns = [t.rounded() for t in build_turns(segments, options.min_words)]
        if not turns:
            raise TranscriptionError("the transcription produced no text.")

        location = self._transcripts.save(key, turns)
        speakers = sorted({t.speaker for t in turns})
        log.info(
            f"{len(turns)} turns, {len(speakers)} speakers ({', '.join(speakers)}) -> {location}"
        )

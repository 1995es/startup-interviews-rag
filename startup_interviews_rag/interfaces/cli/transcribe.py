"""YouTube URL -> speaker-attributed transcript (stage 1 of the pipeline), the
entry point for a video.

- Video metadata (as `yt-dlp --dump-json`, without downloading) into
  `meta/<id>.json`.
- Audio into `audio/<id>.wav` (16 kHz mono), transcribed with WhisperX,
  aligned word by word and diarized into speaker turns: `transcripts/<id>.json`,
  a list of {text, speaker, start, end}.

Metadata and transcript are reused if they already exist (no network, no
WhisperX); `--force` redoes them. The wav is never downloaded twice. Nothing
here is specific to the LLM: `ingest.py` reads the transcript next.

    poetry run python startup_interviews_rag/interfaces/cli/transcribe.py \
        "https://www.youtube.com/watch?v=..." --language es --min-speakers 2

Speaker diarization needs HF_TOKEN (environment or .env) and accepted terms
for pyannote/speaker-diarization-3.1 on huggingface.co. Without it the audio
is still transcribed, but every turn comes out as SPEAKER_00.
"""

import argparse
from dataclasses import replace
from pathlib import Path

from startup_interviews_rag import container
from startup_interviews_rag.application.ports.transcription import TranscriptionOptions
from startup_interviews_rag.config import Settings
from startup_interviews_rag.entrypoint import cli_entrypoint


def add_transcription_args(ap: argparse.ArgumentParser) -> None:
    """The WhisperX flags, passed through to the transcription as-is."""
    ap.add_argument(
        "--model", default=TranscriptionOptions.model, help="Whisper model (tiny..large-v3)"
    )
    ap.add_argument("--language", help="language code, e.g. en (auto-detected if omitted)")
    ap.add_argument("--min-speakers", type=int)
    ap.add_argument("--max-speakers", type=int)
    ap.add_argument(
        "--min-words",
        type=int,
        default=TranscriptionOptions.min_words,
        help="shorter turns are merged into their neighbour",
    )


def transcription_options(args: argparse.Namespace) -> TranscriptionOptions:
    return TranscriptionOptions(
        model=args.model,
        language=args.language,
        min_speakers=args.min_speakers,
        max_speakers=args.max_speakers,
        min_words=args.min_words,
    )


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="YouTube URL -> speaker-attributed transcript")
    ap.add_argument("url", help="video URL")
    ap.add_argument(
        "-o",
        "--out-dir",
        default="transcripts",
        help="transcript folder (default: transcripts/)",
    )
    ap.add_argument(
        "--force",
        action="store_true",
        help=(
            "refetch metadata and re-transcribe even if meta/<id>.json and "
            "transcripts/<id>.json exist"
        ),
    )
    add_transcription_args(ap)
    return ap.parse_args()


@cli_entrypoint
def main() -> None:
    args = parse_args()
    settings = replace(Settings.from_env(), transcripts_dir=Path(args.out_dir))
    container.transcribe_video(settings).execute(
        args.url, transcription_options(args), force=args.force
    )


if __name__ == "__main__":
    main()

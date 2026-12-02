"""Transcript -> chunks ready to embed (stage 2, docs/llm-ingestion.md).

Reads `transcripts/<id>.json` + `meta/<id>.json` and, per episode:

- 2.1 numbers turns and sentences into `numbered_transcripts/<id>.txt` + `.json`
  (rebuilt on every run);
- 2.2 makes one LLM call and stores the response in `segments/<id>.json`,
  skipped when a cached record matches the model, the prompt version and
  --max-turn-words;
- 2.3 validates it, retrying once with the errors; if the retry fails too,
  the episode gets no chunks;
- 2.4 to 2.6 cut `chunks/<id>.json` from the original transcript, with
  timestamps, a video link and a contextual header. No LLM calls, so the
  chunks are rebuilt on every run.

The provider comes from LLM_PROVIDER in .env (default anthropic) or
--provider; its API key from ANTHROPIC_API_KEY or OPENROUTER_API_KEY.

    # one episode; all of transcripts/ without an id; --force ignores the cache
    poetry run python startup_interviews_rag/interfaces/cli/ingest.py yOLw6ncCJwY
    poetry run python startup_interviews_rag/interfaces/cli/ingest.py
    poetry run python startup_interviews_rag/interfaces/cli/ingest.py yOLw6ncCJwY --force
    poetry run python startup_interviews_rag/interfaces/cli/ingest.py yOLw6ncCJwY \
        --provider openrouter
"""

import argparse
import logging
import sys
from dataclasses import replace
from pathlib import Path

from startup_interviews_rag import container
from startup_interviews_rag.application.ports.llm import DEFAULT_EFFORT, EFFORTS
from startup_interviews_rag.config import Settings
from startup_interviews_rag.domain.errors import StartupInterviewsRagError
from startup_interviews_rag.domain.numbering import DEFAULT_MAX_TURN_WORDS
from startup_interviews_rag.entrypoint import cli_entrypoint

log = logging.getLogger("startup_interviews_rag.cli.ingest")


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="transcripts/<id>.json -> chunks/<id>.json, segmented by an LLM (stage 2)"
    )
    ap.add_argument(
        "video_ids", nargs="*", help="video IDs (default: every episode in transcripts/)"
    )
    ap.add_argument("--transcripts-dir", default="transcripts", help="transcript folder")
    ap.add_argument(
        "--numbered-dir",
        default="numbered_transcripts",
        help="where the numbered transcript is written",
    )
    ap.add_argument("--segments-dir", default="segments", help="where the LLM response is cached")
    ap.add_argument("--chunks-dir", default="chunks", help="where the chunks are written")
    ap.add_argument(
        "--max-turn-words",
        type=int,
        default=DEFAULT_MAX_TURN_WORDS,
        help="longer turns are split into sentences the LLM can cut at",
    )
    ap.add_argument(
        "--provider",
        choices=container.LLM_PROVIDERS,
        help="LLM provider (default: LLM_PROVIDER from .env, else anthropic)",
    )
    ap.add_argument("--model", help="model id (default: the provider's default)")
    ap.add_argument("--effort", default=DEFAULT_EFFORT, choices=EFFORTS)
    ap.add_argument(
        "--force", action="store_true", help="call the LLM even if a valid cache entry exists"
    )
    return ap.parse_args()


@cli_entrypoint
def main() -> None:
    args = parse_args()
    settings = Settings.from_env()
    settings = replace(
        settings,
        transcripts_dir=Path(args.transcripts_dir),
        numbered_transcripts_dir=Path(args.numbered_dir),
        segments_dir=Path(args.segments_dir),
        chunks_dir=Path(args.chunks_dir),
        llm_provider=args.provider or settings.llm_provider,
        llm_model=args.model or settings.llm_model,
    )
    use_case = container.ingest_episode(settings)

    available = use_case.episodes()
    vids = args.video_ids or available
    if not vids:
        sys.exit(f"ERROR: no episodes in {settings.transcripts_dir} (run transcribe.py first).")
    for vid in vids:
        if vid not in available:
            sys.exit(f"ERROR: {settings.transcripts_dir / vid}.json is missing")

    failed: list[str] = []
    invalid: list[str] = []
    for vid in vids:
        try:
            result = use_case.execute(
                vid, effort=args.effort, force=args.force, max_turn_words=args.max_turn_words
            )
        except StartupInterviewsRagError as exc:
            log.info(f"{vid}: ERROR {exc}")
            failed.append(vid)
            continue
        if result.status == "invalid":
            invalid.append(vid)

    if invalid:
        log.info(
            f"{len(invalid)} of {len(vids)} got no chunks, their segmentation does not "
            f"validate (--force segments them again): {', '.join(invalid)}"
        )
    if failed:
        sys.exit(f"{len(failed)} of {len(vids)} failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()

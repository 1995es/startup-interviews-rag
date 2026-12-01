"""Validated segmentation -> chunks ready to embed (steps 4-6 of
docs/llm-ingestion.md).

Reads `segments/<id>.json` and `llm_input/<id>.json` and writes
`chunks/<id>.json`: one chunk per non-filler unit, cut from the original
transcript, with timestamps, a video link and a contextual header. No LLM
calls, so it is regenerated on every run. Episodes whose segmentation fell
back to the deterministic ingestion, or no longer validates, are skipped.

    # one episode; every episode in segments/ without an id
    poetry run python startup_interviews_rag/interfaces/cli/chunk.py yOLw6ncCJwY
    poetry run python startup_interviews_rag/interfaces/cli/chunk.py
"""

import argparse
import logging
import sys
from dataclasses import replace
from pathlib import Path

from startup_interviews_rag import container
from startup_interviews_rag.config import Settings
from startup_interviews_rag.domain.errors import StartupInterviewsRagError
from startup_interviews_rag.interfaces.cli._common import cli_entrypoint

log = logging.getLogger("startup_interviews_rag.cli.chunk")


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="segments/<id>.json + llm_input/<id>.json -> chunks/<id>.json (steps 4-6)"
    )
    ap.add_argument("video_ids", nargs="*", help="video IDs (default: every episode in segments/)")
    ap.add_argument("--in-dir", default="llm_input")
    ap.add_argument("--segments-dir", default="segments")
    ap.add_argument("-o", "--out-dir", default="chunks")
    return ap.parse_args()


@cli_entrypoint
def main() -> None:
    args = parse_args()
    settings = replace(
        Settings(),
        llm_input_dir=Path(args.in_dir),
        segments_dir=Path(args.segments_dir),
        chunks_dir=Path(args.out_dir),
    )
    use_case = container.build_chunks(settings)

    available = use_case.episodes()
    vids = args.video_ids or available
    if not vids:
        sys.exit(f"ERROR: no episodes in {settings.segments_dir} (run segment.py first).")
    for vid in vids:
        if vid not in available:
            sys.exit(f"ERROR: {settings.segments_dir / vid}.json is missing")

    failed: list[str] = []
    skipped: dict[str, list[str]] = {"fallback": [], "invalid": []}
    for vid in vids:
        try:
            result = use_case.execute(vid)
        except StartupInterviewsRagError as exc:
            log.info(f"{vid}: ERROR {exc}")
            failed.append(vid)
            continue
        if result.status in skipped:
            skipped[result.status].append(vid)

    if skipped["fallback"]:
        log.info(
            f"{len(skipped['fallback'])} of {len(vids)} skipped, they need the deterministic "
            f"ingestion (not implemented yet): {', '.join(skipped['fallback'])}"
        )
    if skipped["invalid"]:
        log.info(
            f"{len(skipped['invalid'])} of {len(vids)} skipped, their segmentation does not "
            f"validate against llm_input/ (run segment.py --force): {', '.join(skipped['invalid'])}"
        )
    if failed:
        sys.exit(f"{len(failed)} of {len(vids)} failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()

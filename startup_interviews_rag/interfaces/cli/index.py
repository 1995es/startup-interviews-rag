"""Chunks -> searchable points in Qdrant (stage 3, docs/indexing.md).

Reads `chunks/<id>.json` and, per episode:

- 3.1 computes the BGE-M3 vectors of every chunk and every question on the
  local machine (`dense_text`, `questions`, `sparse`);
- 3.2 replaces the points of the episode in the `itnig_chunks` collection:
  it deletes all of them, then stores one point per chunk. A rerun gives the
  same state, with no duplicate and no stale points.

An ID with no chunks file loses its points, and the command reports it.
Qdrant must run first (`docker compose up -d`); QDRANT_URL in .env or
--qdrant-url changes its address. The first run downloads the model (about
2.3 GB); later runs use the local cache.

    # one episode; every file in chunks/ without an ID
    poetry run python startup_interviews_rag/interfaces/cli/index.py yOLw6ncCJwY
    poetry run python startup_interviews_rag/interfaces/cli/index.py
"""

import argparse
import logging
import sys
from dataclasses import replace
from pathlib import Path

from startup_interviews_rag import container
from startup_interviews_rag.config import Settings
from startup_interviews_rag.domain.errors import StartupInterviewsRagError
from startup_interviews_rag.entrypoint import cli_entrypoint

log = logging.getLogger("startup_interviews_rag.cli.index")


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="chunks/<id>.json -> points in the Qdrant collection (stage 3)"
    )
    ap.add_argument("video_ids", nargs="*", help="video IDs (default: every episode in chunks/)")
    ap.add_argument("--chunks-dir", default="chunks", help="chunk folder")
    ap.add_argument("--qdrant-url", help="Qdrant URL (default: QDRANT_URL, else localhost:6333)")
    return ap.parse_args()


@cli_entrypoint
def main() -> None:
    args = parse_args()
    settings = Settings.from_env()
    settings = replace(
        settings,
        chunks_dir=Path(args.chunks_dir),
        qdrant_url=args.qdrant_url or settings.qdrant_url,
    )
    use_case = container.index_episode(settings)

    vids = args.video_ids or use_case.episodes()
    if not vids:
        sys.exit(f"ERROR: no episodes in {settings.chunks_dir} (run ingest.py first).")

    # Outside the loop: a Qdrant that is not reachable stops the command here,
    # with one line and before the model loads.
    use_case.prepare()

    failed: list[str] = []
    missing: list[str] = []
    for vid in vids:
        try:
            result = use_case.execute(vid)
        except StartupInterviewsRagError as exc:
            log.info(f"{vid}: ERROR {exc}")
            failed.append(vid)
            continue
        if result.status == "missing":
            missing.append(vid)

    if missing:
        log.info(
            f"{len(missing)} of {len(vids)} have no file in {settings.chunks_dir}, "
            f"their points are deleted: {', '.join(missing)}"
        )
    if failed:
        sys.exit(f"{len(failed)} of {len(vids)} failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()

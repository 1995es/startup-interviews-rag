"""Runs a check query on the Qdrant collection and prints the best chunks.

This tool is for people: it shows that the load of stage 3 works
(docs/indexing.md). The query is embedded with BGE-M3, and the three
vectors (`dense_text`, `questions`, `sparse`) are fused with RRF in one
Qdrant call. Stage 4 owns the real retrieval. Nothing in the pipeline reads
its output.

The output is ASCII only, so accents are removed: "Uyà" prints as "Uya".

    poetry run python startup_interviews_rag/utils/search_index.py \
        "¿Cómo consigo mis primeros clientes?"
    poetry run python startup_interviews_rag/utils/search_index.py "freemium" --limit 10
"""

import argparse
import unicodedata
from dataclasses import replace

from startup_interviews_rag import container
from startup_interviews_rag.application.ports.vector_index import SearchHit
from startup_interviews_rag.config import Settings
from startup_interviews_rag.entrypoint import cli_entrypoint


def ascii_text(text: str) -> str:
    """Removes the accents and drops what has no ASCII form ("¿", "«")."""
    decomposed = unicodedata.normalize("NFKD", text)
    return decomposed.encode("ascii", "ignore").decode("ascii")


def first_speaker(payload: dict) -> str:
    """`Name (Company)` of the speaker with most words, or the label."""
    speakers = payload.get("speakers") or []
    if not speakers:
        return "-"
    speaker = speakers[0]
    name = speaker.get("name")
    if not name:
        return speaker.get("label") or "-"
    return f"{name} ({speaker['company']})" if speaker.get("company") else name


def format_hit(rank: int, hit: SearchHit) -> str:
    payload = hit.payload
    return ascii_text(
        f"{rank}. [{hit.score:.3f}] {payload.get('title', '')}\n"
        f"   {first_speaker(payload)} - {payload.get('url', '')}"
    )


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Check query on the Qdrant collection (stage 3).")
    ap.add_argument("query", help="the question, in Spanish like the corpus")
    ap.add_argument("--limit", type=int, default=5, help="how many chunks to print")
    ap.add_argument("--qdrant-url", help="Qdrant URL (default: QDRANT_URL, else localhost:6333)")
    return ap.parse_args()


@cli_entrypoint
def main() -> None:
    args = parse_args()
    settings = Settings.from_env()
    settings = replace(settings, qdrant_url=args.qdrant_url or settings.qdrant_url)

    hits = container.search_chunks(settings).execute(args.query, limit=args.limit)
    if not hits:
        print("No results: the collection is empty (run index.py first).")
    for rank, hit in enumerate(hits, start=1):
        print(format_hit(rank, hit))


if __name__ == "__main__":
    main()

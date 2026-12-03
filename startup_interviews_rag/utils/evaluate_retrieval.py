"""Measures the retrieval of stage 4 on a fixed list of questions
(docs/answering.md, "Evaluation"). There is no LLM call.

Each question in `evaluation/questions.json` has the video and the second
where an episode answers it. A source is a hit when it is a chunk of that
video and its `[start, end]`, with a margin of 30 s, holds that second. The
tool prints the rank of the first hit for each question, then hit@1, hit@3,
hit@k and the mean reciprocal rank (MRR).

The output is ASCII only, so accents are removed.

    poetry run python startup_interviews_rag/utils/evaluate_retrieval.py
    poetry run python startup_interviews_rag/utils/evaluate_retrieval.py --k 12 --kind attribution
"""

import argparse
import json
from dataclasses import dataclass, replace
from pathlib import Path

from startup_interviews_rag import container
from startup_interviews_rag.config import Settings
from startup_interviews_rag.domain.answering import Source
from startup_interviews_rag.domain.errors import StartupInterviewsRagError
from startup_interviews_rag.entrypoint import cli_entrypoint
from startup_interviews_rag.utils.search_index import ascii_text

QUESTIONS = Path("evaluation/questions.json")
MARGIN_S = 30.0
KINDS = ("topic", "fact", "attribution")
REQUIRED = ("id", "question", "video_id", "second", "kind")


class EvaluationError(StartupInterviewsRagError):
    """The questions file is not valid."""


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    video_id: str
    second: float
    kind: str


def parse_questions(entries: list[dict]) -> list[Question]:
    """The questions of the file. Raises EvaluationError, with the `id`, for
    an entry with a missing or wrong field."""
    questions = []
    for n, entry in enumerate(entries, start=1):
        name = entry.get("id") or f"entry {n}"
        missing = [f for f in REQUIRED if entry.get(f) in (None, "")]
        if missing:
            raise EvaluationError(f"{name}: missing {', '.join(missing)}")
        if entry["kind"] not in KINDS:
            raise EvaluationError(f"{name}: unknown kind '{entry['kind']}'")
        if not isinstance(entry["second"], int | float):
            raise EvaluationError(f"{name}: second must be a number")
        questions.append(
            Question(
                entry["id"],
                entry["question"],
                entry["video_id"],
                float(entry["second"]),
                entry["kind"],
            )
        )
    return questions


def is_hit(source: Source, question: Question, margin: float = MARGIN_S) -> bool:
    if source.video_id != question.video_id or source.start is None:
        return False
    end = source.end if source.end is not None else source.start
    return source.start - margin <= question.second <= end + margin


def first_hit_rank(sources: list[Source], question: Question) -> int | None:
    """The rank (from 1) of the first hit, or None for a miss."""
    for rank, source in enumerate(sources, start=1):
        if is_hit(source, question):
            return rank
    return None


def summarize(ranks: list[int | None], k: int) -> dict[str, float]:
    """hit@1, hit@3, hit@k and MRR, as fractions of the questions."""
    total = len(ranks) or 1
    hits = [r for r in ranks if r is not None]
    return {
        "hit@1": sum(r <= 1 for r in hits) / total,
        "hit@3": sum(r <= 3 for r in hits) / total,
        f"hit@{k}": sum(r <= k for r in hits) / total,
        "mrr": sum(1 / r for r in hits) / total,
    }


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Measure the retrieval of stage 4 (no LLM).")
    ap.add_argument("--questions", type=Path, default=QUESTIONS, help="the questions file")
    ap.add_argument("--k", type=int, help="the number of sources (default: RETRIEVAL_K, else 8)")
    ap.add_argument("--kind", choices=KINDS, help="only the questions of this kind")
    ap.add_argument("--qdrant-url", help="Qdrant URL (default: QDRANT_URL, else localhost:6333)")
    return ap.parse_args()


@cli_entrypoint
def main() -> None:
    args = parse_args()
    settings = Settings.from_env()
    settings = replace(
        settings,
        qdrant_url=args.qdrant_url or settings.qdrant_url,
        retrieval_k=args.k or settings.retrieval_k,
    )
    questions = parse_questions(json.loads(args.questions.read_text(encoding="utf-8")))
    if args.kind:
        questions = [q for q in questions if q.kind == args.kind]

    retrieve = container.retrieve_sources(settings)
    ranks = []
    for q in questions:
        rank = first_hit_rank(retrieve.execute(q.question), q)
        ranks.append(rank)
        result = f"hit@{rank}" if rank else "miss"
        print(ascii_text(f"{q.id} {result:<6} {q.kind:<11} {q.video_id} {q.question}"))

    totals = summarize(ranks, settings.retrieval_k)
    print(f"\n{len(questions)} questions, k = {settings.retrieval_k}")
    print("  ".join(f"{name} {value:.2f}" for name, value in totals.items()))


if __name__ == "__main__":
    main()

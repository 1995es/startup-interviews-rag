"""Point building (steps 3.1 and 3.2 of docs/indexing.md): a chunk document
(`chunks/<id>.json`) and its vectors -> the Qdrant points of the episode.
Pure logic, with no I/O.

Each chunk becomes one point:

    id          the chunk `id`, as it is (the chunk IDs are stable)
    dense_text  the dense vector of the embedding input
    sparse      the sparse vector of the embedding input
    questions   one dense vector for each question; absent when there are none
    payload     the chunk fields and the episode fields that a search returns

The embedding input is the `header`, a blank line, then the `text_embed`.
"""

from dataclasses import dataclass

# The named vectors of a point. The Qdrant adapter uses the same names.
DENSE_TEXT = "dense_text"
QUESTIONS = "questions"
SPARSE = "sparse"

# The payload `type` of a chunk point. Stage 4 adds episode points.
CHUNK_TYPE = "chunk"

# Chunk fields that the payload does not hold: `id` is the point ID, and the
# others are only for the ingestion.
NOT_IN_PAYLOAD = ("id", "from", "to", "word_count")


@dataclass(frozen=True)
class SparseVector:
    """Token IDs and their weights, in the same order."""

    indices: list[int]
    values: list[float]


@dataclass(frozen=True)
class Embedding:
    """The vectors of one text: one dense vector and one sparse vector."""

    dense: list[float]
    sparse: SparseVector


Vector = list[float] | list[list[float]] | SparseVector


@dataclass(frozen=True)
class Point:
    """One point of the collection: an ID, named vectors and a payload."""

    id: str
    vectors: dict[str, Vector]
    payload: dict


def embedding_input(chunk: dict) -> str:
    """The `header`, a blank line, then the `text_embed`. An empty part is
    left out, with no blank lines in front of the text."""
    return "\n\n".join(part for part in (chunk["header"], chunk["text_embed"]) if part)


def chunk_payload(document: dict, chunk: dict) -> dict:
    """The chunk fields without `id`, `from`, `to` and `word_count`, plus
    `video_id`, `episode` (without `episode_summary`), `segmentation` and
    `type`."""
    episode = {k: v for k, v in document["episode"].items() if k != "episode_summary"}
    return {
        "type": CHUNK_TYPE,
        "video_id": document["video_id"],
        "episode": episode,
        "segmentation": document["segmentation"],
        **{k: v for k, v in chunk.items() if k not in NOT_IN_PAYLOAD},
    }


def embedding_texts(document: dict) -> list[str]:
    """Every text of the episode to embed, in one list: the embedding input
    of each chunk, in chunk order, then every question, in chunk order."""
    chunks = document["chunks"]
    return [embedding_input(c) for c in chunks] + [q for c in chunks for q in c["questions"]]


def episode_points(document: dict, embeddings: list[Embedding]) -> list[Point]:
    """One point for each chunk. `embeddings` are the vectors of
    `embedding_texts(document)`, in the same order."""
    chunks = document["chunks"]
    expected = len(chunks) + sum(len(c["questions"]) for c in chunks)
    if len(embeddings) != expected:
        raise ValueError(f"expected {expected} embeddings, got {len(embeddings)}")
    questions = iter(embeddings[len(chunks) :])
    return [
        _chunk_point(document, chunk, text, [next(questions).dense for _ in chunk["questions"]])
        for chunk, text in zip(chunks, embeddings, strict=False)
    ]


def _chunk_point(
    document: dict, chunk: dict, text: Embedding, questions: list[list[float]]
) -> Point:
    vectors: dict[str, Vector] = {DENSE_TEXT: text.dense, SPARSE: text.sparse}
    if questions:
        vectors[QUESTIONS] = questions
    return Point(id=chunk["id"], vectors=vectors, payload=chunk_payload(document, chunk))

"""The Qdrant adapter on the client's local mode, QdrantClient(":memory:"):
the real API, with no server and no network."""

import httpx
import pytest
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException

from startup_interviews_rag.application.ports.vector_index import VectorIndexError
from startup_interviews_rag.domain.indexing import (
    DENSE_TEXT,
    QUESTIONS,
    SPARSE,
    Embedding,
    Point,
    SparseVector,
)
from startup_interviews_rag.infrastructure.vector_index.qdrant_index import QdrantVectorIndex

# The local mode warns that it ignores payload indexes; a server uses them.
pytestmark = pytest.mark.filterwarnings("ignore:Payload indexes:UserWarning")

COLLECTION = "test_chunks"
URL = "http://localhost:6333"
IDS = [
    "00000000-0000-0000-0000-00000000000a",
    "00000000-0000-0000-0000-00000000000b",
    "00000000-0000-0000-0000-00000000000c",
    "00000000-0000-0000-0000-00000000000d",
]


def point(id_: str, video_id: str, axis: int, questions: bool = True) -> Point:
    dense = [1.0 if i == axis else 0.0 for i in range(4)]
    vectors = {DENSE_TEXT: dense, SPARSE: SparseVector([axis], [1.0])}
    if questions:
        vectors[QUESTIONS] = [dense, [0.5, 0.5, 0.5, 0.5]]
    return Point(id_, vectors, {"type": "chunk", "video_id": video_id, "title": f"T{axis}"})


def make() -> tuple[QdrantVectorIndex, QdrantClient]:
    client = QdrantClient(":memory:")
    index = QdrantVectorIndex(client, COLLECTION, URL)
    index.ensure_collection(4)
    return index, client


def stored(client: QdrantClient) -> dict[str, models.Record]:
    records, _ = client.scroll(COLLECTION, with_vectors=True, limit=100)
    return {str(r.id): r for r in records}


def test_ensure_collection_creates_the_three_named_vectors():
    index, client = make()
    params = client.get_collection(COLLECTION).config.params
    assert set(params.vectors) == {DENSE_TEXT, QUESTIONS}
    assert params.vectors[DENSE_TEXT].size == 4
    assert params.vectors[QUESTIONS].multivector_config.comparator == (
        models.MultiVectorComparator.MAX_SIM
    )
    assert set(params.sparse_vectors) == {SPARSE}

    index.ensure_collection(4)  # a second call changes nothing
    assert client.get_collection(COLLECTION).config.params == params


def test_ensure_collection_keeps_the_points_of_an_existing_collection():
    index, client = make()
    index.replace_episode("vid", [point(IDS[0], "vid", 0)])
    index.ensure_collection(4)
    assert set(stored(client)) == {IDS[0]}


def test_replace_stores_the_points_with_payload_and_vectors():
    index, client = make()
    index.replace_episode("vid", [point(IDS[0], "vid", 0), point(IDS[1], "vid", 1, False)])

    records = stored(client)
    assert set(records) == {IDS[0], IDS[1]}
    first, second = records[IDS[0]], records[IDS[1]]
    assert first.payload == {"type": "chunk", "video_id": "vid", "title": "T0"}
    assert set(first.vector) == {DENSE_TEXT, QUESTIONS, SPARSE}
    assert len(first.vector[QUESTIONS]) == 2
    assert first.vector[SPARSE].indices == [0]
    assert set(second.vector) == {DENSE_TEXT, SPARSE}


def test_a_second_replace_keeps_only_the_new_points_of_the_episode():
    index, client = make()
    index.replace_episode("vid", [point(IDS[0], "vid", 0), point(IDS[1], "vid", 1)])
    index.replace_episode("other", [point(IDS[3], "other", 3)])
    index.replace_episode("vid", [point(IDS[0], "vid", 0), point(IDS[2], "vid", 2)])
    assert set(stored(client)) == {IDS[0], IDS[2], IDS[3]}


def test_delete_of_an_episode_with_no_points_raises_nothing():
    index, client = make()
    index.delete_episode("nothing")
    assert stored(client) == {}


def test_search_returns_the_point_that_matches_the_query_first():
    index, _ = make()
    index.replace_episode(
        "vid", [point(IDS[0], "vid", 0), point(IDS[1], "vid", 1), point(IDS[2], "vid", 2, False)]
    )
    query = Embedding([0.0, 1.0, 0.0, 0.0], SparseVector([1], [1.0]))

    hits = index.search(query, limit=2)

    assert len(hits) == 2
    assert hits[0].id == IDS[1]
    assert hits[0].payload["title"] == "T1"
    assert hits[0].score >= hits[1].score


class Unreachable:
    """A client whose server does not answer."""

    def __getattr__(self, name):
        def call(*args, **kwargs):
            raise ResponseHandlingException(httpx.ConnectError("Connection refused"))

        return call


def test_a_connection_error_names_the_url_and_how_to_start_qdrant():
    index = QdrantVectorIndex(Unreachable(), COLLECTION, URL)
    with pytest.raises(VectorIndexError, match="docker compose up -d") as error:
        index.ensure_collection(4)
    assert URL in str(error.value)

"""`VectorIndex` on Qdrant (step 3.2 of docs/indexing.md).

The collection schema is fixed here:

    dense_text  dense, cosine
    questions   dense, cosine, multivector with the MAX_SIM comparator
    sparse      sparse, no IDF modifier: BGE-M3 learns its own weights

and a keyword payload index on `video_id`, for the delete filter.
`ensure_collection` only creates a collection that does not exist. It does
not compare an existing collection with this schema: after a schema change,
delete the collection by hand (docs/indexing.md tells how).

A replace is a delete by `video_id`, then an upsert. The two steps are not
atomic. A crash between them leaves the episode with no points, and the
next run repairs it.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from startup_interviews_rag.application.ports.vector_index import (
    SearchHit,
    VectorIndex,
    VectorIndexError,
)
from startup_interviews_rag.domain.indexing import (
    DENSE_TEXT,
    QUESTIONS,
    SPARSE,
    Embedding,
    Point,
    SparseVector,
)

# Each vector gives this many candidates for each result, before the fusion.
PREFETCH_FACTOR = 4


class QdrantVectorIndex(VectorIndex):
    """`url` is only for the error messages: the client already has it."""

    def __init__(self, client: QdrantClient, collection: str, url: str) -> None:
        self._client = client
        self._collection = collection
        self._url = url

    def ensure_collection(self, dimension: int) -> None:
        with self._errors():
            if self._client.collection_exists(self._collection):
                return
            self._client.create_collection(
                self._collection,
                vectors_config={
                    DENSE_TEXT: models.VectorParams(
                        size=dimension, distance=models.Distance.COSINE
                    ),
                    QUESTIONS: models.VectorParams(
                        size=dimension,
                        distance=models.Distance.COSINE,
                        multivector_config=models.MultiVectorConfig(
                            comparator=models.MultiVectorComparator.MAX_SIM
                        ),
                    ),
                },
                sparse_vectors_config={SPARSE: models.SparseVectorParams()},
            )
            self._client.create_payload_index(
                self._collection, "video_id", models.PayloadSchemaType.KEYWORD
            )

    def replace_episode(self, video_id: str, points: list[Point]) -> None:
        self.delete_episode(video_id)
        if not points:
            return
        with self._errors():
            self._client.upsert(
                self._collection, points=[_point_struct(p) for p in points], wait=True
            )

    def delete_episode(self, video_id: str) -> None:
        with self._errors():
            self._client.delete(
                self._collection,
                points_selector=models.FilterSelector(
                    filter=models.Filter(
                        must=[
                            models.FieldCondition(
                                key="video_id", match=models.MatchValue(value=video_id)
                            )
                        ]
                    )
                ),
                wait=True,
            )

    def search(self, query: Embedding, limit: int) -> list[SearchHit]:
        """One call: three prefetches fused by RRF. Qdrant rejects a flat
        vector for a multivector name, so `questions` gets a one-row
        multivector."""
        candidates = limit * PREFETCH_FACTOR
        with self._errors():
            response = self._client.query_points(
                self._collection,
                prefetch=[
                    models.Prefetch(query=query.dense, using=DENSE_TEXT, limit=candidates),
                    models.Prefetch(query=[query.dense], using=QUESTIONS, limit=candidates),
                    models.Prefetch(query=_sparse(query.sparse), using=SPARSE, limit=candidates),
                ],
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                limit=limit,
                with_payload=True,
            )
        return [SearchHit(str(p.id), p.score, p.payload or {}) for p in response.points]

    @contextmanager
    def _errors(self) -> Iterator[None]:
        """Translates the client exceptions into VectorIndexError."""
        try:
            yield
        except ResponseHandlingException as exc:
            raise VectorIndexError(
                f"Qdrant at {self._url} is not reachable ({exc}). "
                "Start it with `docker compose up -d`, or set QDRANT_URL."
            ) from exc
        except UnexpectedResponse as exc:
            raise VectorIndexError(f"Qdrant at {self._url} refused the request: {exc}") from exc


def _sparse(vector: SparseVector) -> models.SparseVector:
    return models.SparseVector(indices=vector.indices, values=vector.values)


def _point_struct(point: Point) -> models.PointStruct:
    vectors = {
        name: _sparse(v) if isinstance(v, SparseVector) else v for name, v in point.vectors.items()
    }
    return models.PointStruct(id=point.id, vector=vectors, payload=point.payload)

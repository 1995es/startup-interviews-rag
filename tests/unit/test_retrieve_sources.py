from fakes import FakeEmbedder, MemoryVectorIndex
from startup_interviews_rag.application.ports.vector_index import SearchHit
from startup_interviews_rag.application.use_cases.retrieve_sources import (
    WARM_UP_TEXT,
    RetrieveSources,
)


def hit(id_: str, video_id: str) -> SearchHit:
    payload = {"video_id": video_id, "episode": {"title": "T"}, "start": 10.0, "url": "u"}
    return SearchHit(id_, 0.5, payload)


def test_numbers_the_hits_from_one_in_the_order_of_the_index():
    embedder, index = FakeEmbedder(), MemoryVectorIndex([hit("b", "v2"), hit("a", "v1")])

    sources = RetrieveSources(embedder, index, k=8).execute("primeros clientes")

    assert [(s.number, s.chunk_id, s.video_id) for s in sources] == [(1, "b", "v2"), (2, "a", "v1")]
    assert embedder.calls == [["primeros clientes"]]
    [(query, limit)] = index.searches
    assert limit == 8
    assert query == embedder.embed(["primeros clientes"])[0]


def test_no_hits_give_no_sources():
    assert RetrieveSources(FakeEmbedder(), MemoryVectorIndex([])).execute("x") == []


def test_warm_up_embeds_one_text_and_does_not_search():
    embedder, index = FakeEmbedder(), MemoryVectorIndex([hit("a", "v1")])

    RetrieveSources(embedder, index).warm_up()

    assert embedder.calls == [[WARM_UP_TEXT]]
    assert index.searches == []

from fakes import FakeEmbedder, MemoryVectorIndex
from startup_interviews_rag.application.ports.vector_index import SearchHit
from startup_interviews_rag.application.use_cases.search_chunks import SearchChunks

HITS = [SearchHit("b", 0.9, {"title": "B"}), SearchHit("a", 0.5, {"title": "A"})]


def test_embeds_the_query_once_and_keeps_the_order_of_the_index():
    embedder, index = FakeEmbedder(), MemoryVectorIndex(HITS)
    hits = SearchChunks(embedder, index).execute("primeros clientes", limit=5)

    assert embedder.calls == [["primeros clientes"]]
    assert hits == HITS
    [(query, limit)] = index.searches
    assert limit == 5
    assert query == embedder.embed(["primeros clientes"])[0]

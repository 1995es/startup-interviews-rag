from fakes import FakeEmbedder, MemoryChunkRepository, MemoryVectorIndex
from startup_interviews_rag.application.use_cases.index_episode import IndexEpisode
from startup_interviews_rag.domain.indexing import DENSE_TEXT, QUESTIONS, SPARSE


def chunk(id_: str, questions: list[str]) -> dict:
    return {
        "id": id_,
        "from": "t001",
        "to": "t002",
        "unit_type": "anecdota",
        "title": f"Título {id_}",
        "summary": "Resumen.",
        "raw_tags": [],
        "questions": questions,
        "start": 0.0,
        "end": 10.0,
        "url": "https://www.youtube.com/watch?v=vid",
        "speakers": [],
        "header": f"Cabecera {id_}",
        "text_display": "Ana: Hola.",
        "text_embed": "Hola.",
        "word_count": 1,
        "prev_id": None,
        "next_id": None,
    }


def document(video_id: str, *chunks: dict) -> dict:
    return {
        "video_id": video_id,
        "segmentation": {"provider": "fake", "model": "m", "prompt_version": "seg-2"},
        "episode": {"title": "Episodio", "published": None, "url": "u", "episode_summary": "S"},
        "chunks": list(chunks),
    }


def make(*documents: dict):
    chunks = MemoryChunkRepository()
    for doc in documents:
        chunks.save(doc["video_id"], doc)
    embedder, index = FakeEmbedder(), MemoryVectorIndex()
    return IndexEpisode(chunks, embedder, index), chunks, embedder, index


def test_indexes_every_chunk_with_one_embed_call():
    use_case, _, embedder, index = make(
        document("vid", chunk("a", ["¿Uno?", "¿Dos?"]), chunk("b", []))
    )
    result = use_case.execute("vid")

    assert (result.status, result.points, result.without_questions) == ("indexed", 2, 1)
    assert embedder.calls == [["Cabecera a\n\nHola.", "Cabecera b\n\nHola.", "¿Uno?", "¿Dos?"]]
    assert set(index.points) == {"a", "b"}
    assert len(index.points["a"].vectors[QUESTIONS]) == 2


def test_a_chunk_without_questions_gets_only_the_text_vectors():
    use_case, _, _, index = make(document("vid", chunk("a", ["¿Uno?"]), chunk("b", [])))
    use_case.execute("vid")
    assert set(index.points["b"].vectors) == {DENSE_TEXT, SPARSE}


def test_prepare_ensures_the_collection_without_the_model():
    use_case, _, embedder, index = make()
    use_case.prepare()
    assert index.ensured == [embedder.dimension]
    assert embedder.calls == []


def test_execute_does_not_ensure_the_collection():
    use_case, _, _, index = make(document("vid", chunk("a", [])))
    use_case.execute("vid")
    assert index.ensured == []


def test_a_rerun_replaces_the_points_of_the_episode_only():
    use_case, chunks, _, index = make(
        document("vid", chunk("a", []), chunk("b", [])), document("other", chunk("x", []))
    )
    use_case.execute("vid")
    use_case.execute("other")

    chunks.save("vid", document("vid", chunk("a", []), chunk("c", [])))
    use_case.execute("vid")

    assert set(index.episode("vid")) == {"a", "c"}
    assert set(index.episode("other")) == {"x"}


def test_an_episode_with_no_chunks_loses_its_points_without_embedding():
    use_case, chunks, embedder, index = make(document("vid", chunk("a", [])))
    use_case.execute("vid")
    embedder.calls.clear()

    chunks.save("vid", document("vid"))
    result = use_case.execute("vid")

    assert (result.status, result.points) == ("indexed", 0)
    assert index.episode("vid") == {}
    assert embedder.calls == []


def test_a_missing_chunks_file_deletes_the_points_of_the_episode():
    use_case, chunks, embedder, index = make(document("vid", chunk("a", [])))
    use_case.execute("vid")
    embedder.calls.clear()

    chunks.delete("vid")
    result = use_case.execute("vid")

    assert result.status == "missing"
    assert index.episode("vid") == {}
    assert embedder.calls == []


def test_episodes_are_the_ids_of_the_chunk_repository():
    use_case, *_ = make(document("b"), document("a"))
    assert use_case.episodes() == ["a", "b"]

import pytest

from fakes import FakeEmbedder, FakeLLMProvider, MemoryVectorIndex
from startup_interviews_rag.application.ports.llm import LLMError
from startup_interviews_rag.application.ports.vector_index import SearchHit, VectorIndexError
from startup_interviews_rag.application.use_cases.answer_question import AnswerQuestion
from startup_interviews_rag.application.use_cases.retrieve_sources import RetrieveSources
from startup_interviews_rag.domain.answering import (
    ANSWER_SYSTEM,
    NO_SOURCES_ANSWER,
    REWRITE_SYSTEM,
    ChatMessage,
    QuestionError,
)

HITS = [
    SearchHit(
        "chunk-1",
        0.9,
        {
            "video_id": "yOLw6ncCJwY",
            "episode": {"title": "Nautal", "published": "2020-01-07"},
            "speakers": [{"name": "Octavi Uyà", "company": "Nautal"}],
            "title": "El primer barco",
            "start": 453.8,
            "url": "https://www.youtube.com/watch?v=yOLw6ncCJwY&t=450s",
            "text_display": "Octavi Uyà (Nautal): El primer barco fue el mío.",
        },
    )
]
HISTORY = [
    ChatMessage("user", "¿Cómo empezó Nautal?"),
    ChatMessage("assistant", "Con el barco de Octavi [1]."),
]


def build(llm=None, hits=HITS, index=None):
    embedder = FakeEmbedder()
    index = index or MemoryVectorIndex(hits)
    llm = llm or FakeLLMProvider({"query": "¿Cuántos barcos tenía Nautal al principio?"})
    return AnswerQuestion(RetrieveSources(embedder, index), llm), embedder, llm


def test_first_question_goes_to_the_retrieval_with_no_rewrite():
    use_case, embedder, llm = build()

    answer = use_case.execute("  ¿Cómo consiguió Nautal sus primeros barcos?  ")

    assert llm.requests == []
    assert embedder.calls == [["¿Cómo consiguió Nautal sus primeros barcos?"]]
    assert answer.query == "¿Cómo consiguió Nautal sus primeros barcos?"


def test_follow_up_question_is_rewritten_once_and_the_rewrite_is_embedded():
    use_case, embedder, llm = build()

    answer = use_case.execute("¿Y cuántos tenían?", HISTORY)

    [request] = llm.requests
    assert request.system == REWRITE_SYSTEM
    assert "Assistant: Con el barco de Octavi." in request.prompt
    assert request.prompt.endswith("Last question: ¿Y cuántos tenían?")
    assert embedder.calls == [["¿Cuántos barcos tenía Nautal al principio?"]]
    assert answer.query == "¿Cuántos barcos tenía Nautal al principio?"


def test_answer_request_holds_history_sources_and_the_original_question():
    use_case, _, llm = build()

    list(use_case.execute("¿Y cuántos tenían?", HISTORY).deltas)

    [request] = llm.text_requests
    assert request.system == ANSWER_SYSTEM and request.effort == "low"
    assert [m.text for m in request.messages[:2]] == [
        "¿Cómo empezó Nautal?",
        "Con el barco de Octavi.",
    ]
    last = request.messages[-1]
    assert last.role == "user"
    assert "[1] Octavi Uyà (Nautal)" in last.text
    assert last.text.endswith("Question: ¿Y cuántos tenían?")


def test_sources_come_first_and_the_llm_is_called_only_when_deltas_are_read():
    use_case, _, llm = build(FakeLLMProvider(deltas=["Ho", "la [1]"]))

    answer = use_case.execute("¿Cómo empezó?")

    assert [s.chunk_id for s in answer.sources] == ["chunk-1"]
    assert answer.sources[0].number == 1
    assert llm.text_requests == []
    assert list(answer.deltas) == ["Ho", "la [1]"]


def test_no_hits_give_the_fixed_sentence_and_no_llm_call():
    use_case, _, llm = build(hits=[])

    answer = use_case.execute("¿Qué opinan de la fusión fría?")

    assert answer.sources == []
    assert list(answer.deltas) == [NO_SOURCES_ANSWER]
    assert llm.text_requests == [] and llm.requests == []


def test_index_error_occurs_before_any_delta():
    class FailingIndex(MemoryVectorIndex):
        def search(self, query, limit):
            raise VectorIndexError("Qdrant is not reachable")

    use_case, _, llm = build(index=FailingIndex())

    with pytest.raises(VectorIndexError):
        use_case.execute("¿Cómo empezó?")
    assert llm.text_requests == []


def test_llm_error_after_two_deltas_reaches_the_caller_after_them():
    llm = FakeLLMProvider(deltas=["Ho", "la"], stream_error=LLMError("refusal"))
    use_case, _, _ = build(llm)
    deltas = use_case.execute("¿Cómo empezó?").deltas

    assert [next(deltas), next(deltas)] == ["Ho", "la"]
    with pytest.raises(LLMError):
        next(deltas)


def test_closing_the_deltas_closes_the_llm_stream():
    use_case, _, llm = build(FakeLLMProvider(deltas=["Ho", "la", "!"]))
    deltas = use_case.execute("¿Cómo empezó?").deltas

    next(deltas)
    deltas.close()

    assert llm.stream_closed


def test_empty_question_raises_before_the_retrieval():
    use_case, embedder, _ = build()

    with pytest.raises(QuestionError):
        use_case.execute("   ")
    assert embedder.calls == []

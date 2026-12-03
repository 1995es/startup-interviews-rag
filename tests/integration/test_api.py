"""The API with fakes: no model, no Qdrant and no network."""

import asyncio
import json
import threading

import pytest
from fastapi.testclient import TestClient

from fakes import FakeEmbedder, FakeLLMProvider, MemoryVectorIndex
from startup_interviews_rag.application.ports.embedding import EmbeddingError
from startup_interviews_rag.application.ports.vector_index import SearchHit, VectorIndexError
from startup_interviews_rag.application.use_cases.answer_question import AnswerQuestion
from startup_interviews_rag.application.use_cases.retrieve_sources import RetrieveSources
from startup_interviews_rag.config import Settings
from startup_interviews_rag.interfaces.api import app as app_module
from startup_interviews_rag.interfaces.api import ui_stream
from startup_interviews_rag.interfaces.api.app import MESSAGES, create_app, in_threadpool
from ui_stream import parts

HIT = SearchHit(
    "chunk-1",
    0.9,
    {
        "video_id": "yOLw6ncCJwY",
        "episode": {"title": "Nautal"},
        "start": 453.8,
        "url": "https://www.youtube.com/watch?v=yOLw6ncCJwY&t=450s",
        "text_display": "Octavi: El primer barco fue el mío.",
    },
)


class GatedEmbedder(FakeEmbedder):
    """The warm-up waits for `gate`, so a test sees the API before the load."""

    def __init__(self, gate: threading.Event) -> None:
        super().__init__()
        self.gate = gate

    def embed(self, texts):
        self.gate.wait(5)
        return super().embed(texts)


def chat_body(*texts: str) -> dict:
    roles = ["user", "assistant"]
    return {
        "id": "chat-1",
        "trigger": "submit-message",
        "messages": [
            {"id": f"m{i}", "role": roles[i % 2], "parts": [{"type": "text", "text": t}]}
            for i, t in enumerate(texts)
        ],
    }


def make(llm=None, index=None, embedder=None, **settings):
    llm = llm or FakeLLMProvider({"query": "q"}, deltas=["Ho", "la [1]"])
    retrieve = RetrieveSources(embedder or FakeEmbedder(), index or MemoryVectorIndex([HIT]))
    use_case = AnswerQuestion(retrieve, llm)
    app = create_app(Settings(**settings), answer_question=use_case)
    return app, llm


@pytest.fixture
def client_and_llm():
    app, llm = make()
    with TestClient(app) as client:
        wait_ready(client)
        yield client, llm


def wait_ready(client: TestClient) -> None:
    for _ in range(100):
        if client.get("/api/health").status_code == 200:
            return
        threading.Event().wait(0.01)
    raise AssertionError("the API did not get ready")


def test_chat_streams_the_parts_of_the_protocol(client_and_llm):
    client, llm = client_and_llm

    response = client.post("/api/chat", json=chat_body("¿Cómo empezó Nautal?"))

    assert response.status_code == 200
    assert response.headers["x-vercel-ai-ui-message-stream"] == "v1"
    assert response.headers["content-type"].startswith("text/event-stream")
    events = [e + "\n\n" for e in response.text.split("\n\n") if e]
    got = parts(events)
    assert [p if isinstance(p, str) else p["type"] for p in got] == [
        "start",
        "data-sources",
        "text-start",
        "text-delta",
        "text-delta",
        "text-end",
        "finish",
        "[DONE]",
    ]
    [source] = got[1]["data"]
    assert source["number"] == 1 and source["start"] == 453.8
    assert "text" not in source
    assert [p["delta"] for p in got if isinstance(p, dict) and p["type"] == "text-delta"] == [
        "Ho",
        "la [1]",
    ]
    assert llm.requests == []  # a first question has no rewrite


def test_follow_up_question_sends_the_history(client_and_llm):
    client, llm = client_and_llm

    client.post(
        "/api/chat", json=chat_body("¿Cómo empezó Nautal?", "Con un barco [1].", "¿Y luego?")
    )

    [rewrite] = llm.requests
    assert "Assistant: Con un barco." in rewrite.prompt
    assert llm.text_requests[0].messages[-1].text.endswith("Question: ¿Y luego?")


def test_follow_up_after_a_stopped_answer_sends_no_empty_message(client_and_llm):
    client, llm = client_and_llm

    response = client.post("/api/chat", json=chat_body("¿Cómo empezó Nautal?", "", "¿Y luego?"))

    assert response.status_code == 200
    # The empty answer and its question go, so there is no history to rewrite.
    assert llm.requests == []
    assert len(llm.text_requests[0].messages) == 1


def test_question_of_501_characters_gets_400_and_no_call(client_and_llm):
    client, llm = client_and_llm

    response = client.post("/api/chat", json=chat_body("x" * 501))

    assert response.status_code == 400
    assert response.text == MESSAGES["question"]
    assert llm.text_requests == []


@pytest.mark.parametrize(
    "body",
    [b"not json", json.dumps({"messages": []}).encode(), json.dumps(chat_body("a", "b")).encode()],
)
def test_bad_body_gets_400(client_and_llm, body):
    client, _ = client_and_llm
    response = client.post("/api/chat", content=body, headers={"content-type": "application/json"})
    assert response.status_code == 400


def test_body_of_100_kb_gets_413_and_no_call(client_and_llm):
    client, llm = client_and_llm

    response = client.post("/api/chat", json=chat_body("¿Qué?", "x" * 100_000, "¿Y?"))

    assert response.status_code == 413
    assert llm.text_requests == []


def test_sixth_question_in_one_minute_gets_429():
    app, _ = make(rate_limit_per_minute=5)
    with TestClient(app) as client:
        wait_ready(client)
        codes = [client.post("/api/chat", json=chat_body("¿Qué?")).status_code for _ in range(6)]

    assert codes == [200] * 5 + [429]


def test_daily_limit_gets_503():
    app, _ = make(daily_question_limit=1)
    with TestClient(app) as client:
        wait_ready(client)
        first = client.post("/api/chat", json=chat_body("¿Qué?"))
        second = client.post("/api/chat", json=chat_body("¿Qué?"))

    assert first.status_code == 200
    assert (second.status_code, second.text) == (503, MESSAGES["daily"])


def test_forwarded_for_counts_only_from_a_trusted_proxy():
    def codes(peer: str) -> list[int]:
        app, _ = make(rate_limit_per_minute=1, trusted_proxies="10.0.0.1")
        with TestClient(app, client=(peer, 1234)) as client:
            wait_ready(client)
            return [
                client.post(
                    "/api/chat", json=chat_body("¿Qué?"), headers={"x-forwarded-for": ip}
                ).status_code
                for ip in ("1.1.1.1", "2.2.2.2")
            ]

    # From the proxy, each forwarded address has its own window.
    assert codes("10.0.0.1") == [200, 200]
    # From another client, the header is ignored: both questions share one window.
    assert codes("9.9.9.9") == [200, 429]


def test_health_is_503_until_the_model_loads():
    gate = threading.Event()
    app, _ = make(embedder=GatedEmbedder(gate))
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 503
        assert client.post("/api/chat", json=chat_body("¿Qué?")).status_code == 503
        gate.set()
        wait_ready(client)
        assert client.get("/api/health").json() == {"status": "ok"}


class FlakyEmbedder(FakeEmbedder):
    """The load fails until `gate` is set, as with no network for the first download."""

    def __init__(self, gate: threading.Event) -> None:
        super().__init__()
        self.gate = gate
        self.attempts = 0

    def embed(self, texts):
        self.attempts += 1
        if not self.gate.is_set():
            raise EmbeddingError("BAAI/bge-m3: OSError: no network")
        return super().embed(texts)


def test_a_failed_warm_up_says_unavailable_and_tries_again(monkeypatch):
    monkeypatch.setattr(app_module, "WARM_UP_FIRST_DELAY_S", 0.01)
    gate = threading.Event()
    embedder = FlakyEmbedder(gate)
    app, _ = make(embedder=embedder)
    with TestClient(app) as client:
        for _ in range(100):
            if embedder.attempts >= 2:
                break
            threading.Event().wait(0.01)
        assert embedder.attempts >= 2
        assert client.get("/api/health").json() == {"status": "unavailable"}
        response = client.post("/api/chat", json=chat_body("¿Qué?"))
        assert (response.status_code, response.text) == (503, MESSAGES["unavailable"])

        gate.set()
        wait_ready(client)
        assert client.post("/api/chat", json=chat_body("¿Qué?")).status_code == 200


def test_index_failure_gets_503_with_a_message():
    class FailingIndex(MemoryVectorIndex):
        def search(self, query, limit):
            raise VectorIndexError("Qdrant is not reachable")

    app, llm = make(index=FailingIndex())
    with TestClient(app) as client:
        wait_ready(client)
        response = client.post("/api/chat", json=chat_body("¿Qué?"))

    assert (response.status_code, response.text) == (503, MESSAGES["search_failed"])
    assert llm.text_requests == []


def test_closing_the_response_iterator_closes_the_llm_stream():
    """What Starlette does when the client goes away."""
    llm = FakeLLMProvider(deltas=["Ho", "la", "!"])
    use_case = AnswerQuestion(RetrieveSources(FakeEmbedder(), MemoryVectorIndex([HIT])), llm)
    answer = use_case.execute("¿Qué?")
    events = ui_stream.encode("msg-1", [], answer.deltas, "x")

    async def read_until_first_delta():
        stream = in_threadpool(events)
        async for event in stream:
            if '"text-delta"' in event:
                break
        await stream.aclose()

    asyncio.run(read_until_first_delta())

    assert llm.stream_closed

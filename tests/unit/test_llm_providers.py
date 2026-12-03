"""Both adapters against stub SDK clients: request shape and response
mapping, no network."""

import json
from types import SimpleNamespace as NS

import anthropic
import openai
import pytest

from startup_interviews_rag.application.ports.llm import (
    ChatMessage,
    LLMError,
    StructuredRequest,
    TextRequest,
)
from startup_interviews_rag.domain.answering import (
    REWRITE_SCHEMA,
    answer_messages,
    rewrite_prompt,
    source_from_hit,
)
from startup_interviews_rag.domain.answering import (
    ChatMessage as Msg,
)
from startup_interviews_rag.infrastructure.llm.anthropic_provider import AnthropicProvider
from startup_interviews_rag.infrastructure.llm.offline_provider import NO_SOURCES, OfflineProvider
from startup_interviews_rag.infrastructure.llm.openrouter_provider import OpenRouterProvider

REQUEST = StructuredRequest(
    system="sys",
    prompt="transcript",
    schema={"type": "object"},
    schema_name="seg",
    suffix="retry tail",
    effort="xhigh",
    max_tokens=1000,
)
DATA = {"units": []}
DATA_JSON = json.dumps(DATA)


TEXT_REQUEST = TextRequest(
    system="answer sys",
    messages=(
        ChatMessage("user", "¿Qué?"),
        ChatMessage("assistant", "Eso."),
        ChatMessage("user", "¿Y?"),
    ),
    effort="low",
    max_tokens=500,
)


class StubAnthropic:
    """`deltas` is the text stream; an exception in it is raised there."""

    def __init__(self, message, deltas=()):
        self.message, self.kwargs = message, None
        self.deltas = deltas
        self.beta = NS(messages=NS(stream=self._stream))

    def _stream(self, **kwargs):
        self.kwargs = kwargs
        message = self.message
        deltas = self.deltas

        def text_stream():
            for delta in deltas:
                if isinstance(delta, Exception):
                    raise delta
                yield delta

        class Stream:
            def __enter__(self):
                return NS(
                    get_final_message=lambda: message,
                    request_id="req_a",
                    text_stream=text_stream(),
                )

            def __exit__(self, *exc):
                return False

        return Stream()


def anthropic_message(stop_reason="end_turn", text=DATA_JSON):
    return NS(
        stop_reason=stop_reason,
        stop_details=None,
        model="claude-opus-5",
        content=[NS(type="thinking"), NS(type="text", text=text)],
        usage=NS(
            input_tokens=10,
            output_tokens=3,
            cache_read_input_tokens=None,
            cache_creation_input_tokens=7,
        ),
    )


def test_anthropic_request_and_response():
    client = StubAnthropic(anthropic_message())
    response = AnthropicProvider("k", "claude-opus-5-5", client=client).generate_structured(REQUEST)

    kw = client.kwargs
    assert kw["model"] == "claude-opus-5-5" and kw["system"] == "sys"
    assert kw["messages"][0]["content"] == [
        {"type": "text", "text": "transcript", "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": "retry tail"},
    ]
    assert kw["output_config"] == {
        "effort": "xhigh",
        "format": {"type": "json_schema", "schema": {"type": "object"}},
    }
    assert kw["fallbacks"] == "default"

    assert response.data == DATA and response.request_id == "req_a"
    assert (response.model, response.served_by) == ("claude-opus-5-5", "claude-opus-5")
    assert response.usage.cache_read_input_tokens == 0
    assert response.usage.cache_creation_input_tokens == 7


@pytest.mark.parametrize(
    "message",
    [
        anthropic_message("refusal"),
        anthropic_message("max_tokens"),
        anthropic_message(text="{not json"),
    ],
)
def test_anthropic_failures_raise_llm_error(message):
    with pytest.raises(LLMError):
        AnthropicProvider("k", client=StubAnthropic(message)).generate_structured(REQUEST)


class StubOpenAI:
    """A streamed call returns `completion` as a context manager over its
    chunks; `closed` records that the stream was closed."""

    def __init__(self, completion):
        self.completion, self.kwargs = completion, None
        self.closed = False
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kwargs):
        self.kwargs = kwargs
        if not kwargs.get("stream"):
            return self.completion
        stub = self

        class Stream:
            def __enter__(self):
                return iter(stub.completion)

            def __exit__(self, *exc):
                stub.closed = True
                return False

        return Stream()


def completion(finish_reason="stop", content=DATA_JSON, refusal=None):
    usage = NS(
        prompt_tokens=100,
        completion_tokens=9,
        prompt_tokens_details=NS(cached_tokens=60, cache_write_tokens=30),
    )
    return NS(
        id="gen_1",
        model="anthropic/claude-opus-5-5",
        usage=usage,
        choices=[NS(finish_reason=finish_reason, message=NS(content=content, refusal=refusal))],
    )


def test_openrouter_request_and_response():
    client = StubOpenAI(completion())
    response = OpenRouterProvider("k", client=client).generate_structured(REQUEST)

    kw = client.kwargs
    assert kw["model"] == "anthropic/claude-opus-5-5"
    assert kw["messages"][0] == {"role": "system", "content": "sys"}
    assert kw["messages"][1]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert kw["messages"][1]["content"][1]["text"] == "retry tail"
    assert kw["response_format"]["json_schema"] == {
        "name": "seg",
        "strict": True,
        "schema": {"type": "object"},
    }
    assert kw["extra_body"] == {"reasoning": {"effort": "xhigh"}}

    assert response.data == DATA and response.request_id == "gen_1"
    # prompt_tokens includes cached and written tokens; the port's does not.
    assert response.usage.input_tokens == 10
    assert response.usage.cache_read_input_tokens == 60
    assert response.usage.cache_creation_input_tokens == 30


@pytest.mark.parametrize(
    "bad",
    [
        completion("length"),
        completion("content_filter"),
        completion(refusal="no"),
        completion(content=None),
    ],
)
def test_openrouter_failures_raise_llm_error(bad):
    with pytest.raises(LLMError):
        OpenRouterProvider("k", client=StubOpenAI(bad)).generate_structured(REQUEST)


def test_anthropic_stream_text_yields_deltas_and_sends_the_request():
    client = StubAnthropic(anthropic_message(), deltas=["Ho", "la"])
    provider = AnthropicProvider("k", "claude-opus-5-5", client=client)

    assert list(provider.stream_text(TEXT_REQUEST)) == ["Ho", "la"]
    kw = client.kwargs
    assert kw["model"] == "claude-opus-5-5" and kw["system"] == "answer sys"
    assert kw["messages"] == [
        {"role": "user", "content": "¿Qué?"},
        {"role": "assistant", "content": "Eso."},
        {"role": "user", "content": "¿Y?"},
    ]
    assert kw["output_config"] == {"effort": "low"}
    assert kw["max_tokens"] == 500
    assert kw["fallbacks"] == "default"


def test_anthropic_stream_text_refusal_raises_after_the_deltas():
    client = StubAnthropic(anthropic_message("refusal"), deltas=["Ho"])
    stream = AnthropicProvider("k", client=client).stream_text(TEXT_REQUEST)

    assert next(stream) == "Ho"
    with pytest.raises(LLMError, match="refusal"):
        next(stream)


def test_anthropic_stream_text_api_error_raises_llm_error():
    failure = anthropic.APIError("boom", None, body=None)
    client = StubAnthropic(anthropic_message(), deltas=["Ho", failure])

    with pytest.raises(LLMError, match="boom"):
        list(AnthropicProvider("k", client=client).stream_text(TEXT_REQUEST))


def chunk(content=None, finish_reason=None):
    return NS(choices=[NS(delta=NS(content=content), finish_reason=finish_reason)])


def test_openrouter_stream_text_yields_content_deltas():
    client = StubOpenAI([chunk("Ho"), chunk(""), NS(choices=[]), chunk("la", "stop")])
    provider = OpenRouterProvider("k", client=client)

    assert list(provider.stream_text(TEXT_REQUEST)) == ["Ho", "la"]
    kw = client.kwargs
    assert kw["stream"] is True
    assert kw["messages"][0] == {"role": "system", "content": "answer sys"}
    assert kw["messages"][-1] == {"role": "user", "content": "¿Y?"}
    assert kw["extra_body"] == {"reasoning": {"effort": "low"}}
    assert client.closed


@pytest.mark.parametrize("finish_reason", ["length", "content_filter"])
def test_openrouter_stream_text_bad_finish_raises(finish_reason):
    client = StubOpenAI([chunk("Ho"), chunk(None, finish_reason)])
    with pytest.raises(LLMError):
        list(OpenRouterProvider("k", client=client).stream_text(TEXT_REQUEST))


def test_openrouter_stream_text_sdk_error_raises_llm_error():
    class Failing(StubOpenAI):
        def _create(self, **kwargs):
            raise openai.APIError("boom", None, body=None)

    with pytest.raises(LLMError, match="boom"):
        list(OpenRouterProvider("k", client=Failing([])).stream_text(TEXT_REQUEST))


def test_openrouter_stream_text_early_close_closes_the_stream():
    client = StubOpenAI([chunk("Ho"), chunk("la"), chunk("!")])
    stream = OpenRouterProvider("k", client=client).stream_text(TEXT_REQUEST)

    assert next(stream) == "Ho"
    stream.close()
    assert client.closed


def offline_sources():
    payload = {
        "video_id": "v",
        "episode": {"title": "Nautal", "published": "2020-01-07"},
        "speakers": [{"name": "Octavi Uyà", "company": "Nautal"}],
        "start": 496.0,
        "text_display": "texto",
    }
    return [source_from_hit(n, f"c{n}", {**payload, "title": f"Tema {n}"}) for n in range(1, 7)]


def test_offline_answer_cites_the_first_four_sources_in_order():
    request = TextRequest(
        system="s", messages=answer_messages("¿Qué?", (), offline_sources()), effort="low"
    )
    text = "".join(OfflineProvider(word_delay_s=0).stream_text(request))

    assert "modelo de lenguaje" in text
    assert "- Octavi Uyà (Nautal): Tema 1 [1]." in text
    assert "[4]." in text and "[5]" not in text


def test_offline_answer_without_sources():
    request = TextRequest(system="s", messages=(Msg("user", "Question: ¿Qué?"),))
    assert "".join(OfflineProvider(word_delay_s=0).stream_text(request)) == NO_SOURCES


def test_offline_rewrite_returns_the_last_question():
    prompt = rewrite_prompt("¿Y luego?", (Msg("user", "¿Cómo empezó?"),))
    request = StructuredRequest(system="s", prompt=prompt, schema=REWRITE_SCHEMA)

    assert OfflineProvider().generate_structured(request).data == {"query": "¿Y luego?"}


def test_offline_refuses_the_segmentation():
    with pytest.raises(LLMError, match="stage 4"):
        OfflineProvider().generate_structured(REQUEST)

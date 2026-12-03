"""`LLMProvider` with no model and no network, for a demo without an API key.

- `stream_text` reads the numbered sources in the last user message
  (`domain/answering.py`, `answer_messages`) and writes one short line for
  each of the best sources, with its `[n]` marker. The first line says that
  no language model wrote the answer. The text arrives word by word, as in
  a real stream.
- `generate_structured` answers only the query rewrite of stage 4: the query
  is the last question as it is. Any other schema (the segmentation of
  stage 2) raises LLMError.

Set `LLM_PROVIDER=offline` to use it. The answers are a list of the
retrieved moments, not a summary.
"""

import re
import time
from collections.abc import Iterator

from startup_interviews_rag.application.ports.llm import (
    LLMError,
    LLMProvider,
    StructuredRequest,
    StructuredResponse,
    TextRequest,
    TokenUsage,
)
from startup_interviews_rag.domain.answering import REWRITE_SCHEMA

MODEL = "offline-extractive"
MAX_SOURCES = 4
# The pause after each word, so the web shows a stream.
WORD_DELAY_S = 0.015

# A source header and its topic line, as `domain/answering.py` writes them:
# "[2] Octavi Uyà (Nautal) · «Episode» (2020) · 00:08:19" then "Topic: ...".
SOURCE = re.compile(r"^\[(\d+)\] (.+?) · «.*$\nTopic: (.*)$", re.MULTILINE)
LAST_QUESTION = re.compile(r"Last question: (.*)\Z", re.DOTALL)

# Spanish data. "No language model wrote this answer: these are the moments of
# the interviews that best match your question."
INTRO = (
    "Esta respuesta no la ha escrito un modelo de lenguaje: estos son los momentos "
    "de las entrevistas que mejor encajan con tu pregunta."
)
# "I found no source for this question."
NO_SOURCES = "No he encontrado fuentes para esta pregunta."


class OfflineProvider(LLMProvider):
    def __init__(self, word_delay_s: float = WORD_DELAY_S) -> None:
        self._delay = word_delay_s

    @property
    def name(self) -> str:
        return "offline"

    @property
    def model(self) -> str:
        return MODEL

    def generate_structured(self, request: StructuredRequest) -> StructuredResponse:
        if request.schema != REWRITE_SCHEMA:
            raise LLMError("the offline provider answers only stage 4; use anthropic or openrouter")
        match = LAST_QUESTION.search(request.prompt)
        query = match.group(1).strip() if match else ""
        return StructuredResponse(
            data={"query": query},
            model=MODEL,
            served_by=MODEL,
            request_id=None,
            usage=TokenUsage(0, 0),
        )

    def stream_text(self, request: TextRequest) -> Iterator[str]:
        last = request.messages[-1].text if request.messages else ""
        for word in re.findall(r"\S+\s*", answer_text(last)):
            yield word
            if self._delay:
                time.sleep(self._delay)


def answer_text(last_message: str) -> str:
    """The answer for the last user message: the intro, then one line for
    each of the first MAX_SOURCES sources."""
    sources = SOURCE.findall(last_message)[:MAX_SOURCES]
    if not sources:
        return NO_SOURCES
    lines = [f"- {who}: {topic.strip()} [{number}]." for number, who, topic in sources]
    return INTRO + "\n\n" + "\n".join(lines)

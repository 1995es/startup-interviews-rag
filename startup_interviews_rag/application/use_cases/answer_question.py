import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass

from startup_interviews_rag.application.ports.llm import (
    Effort,
    LLMProvider,
    StructuredRequest,
    TextRequest,
)
from startup_interviews_rag.application.use_cases.retrieve_sources import RetrieveSources
from startup_interviews_rag.domain.answering import (
    ANSWER_SYSTEM,
    NO_SOURCES_ANSWER,
    REWRITE_SCHEMA,
    REWRITE_SYSTEM,
    ChatMessage,
    Source,
    answer_messages,
    check_question,
    rewrite_prompt,
    trim_history,
)

log = logging.getLogger(__name__)

# Thinking tokens count against these limits too.
REWRITE_MAX_TOKENS = 4_000
ANSWER_MAX_TOKENS = 8_000


@dataclass(frozen=True)
class Answer:
    """The sources are known before the first delta. `deltas` calls the LLM
    as the caller reads it, and closing it closes the LLM stream."""

    query: str
    sources: list[Source]
    deltas: Iterator[str]


class AnswerQuestion:
    """Steps 4.1 to 4.3 of docs/answering.md: rewrites a follow-up question
    as a standalone query, retrieves the sources, then streams the answer.

    Errors of the rewrite, the embedder and the index occur in `execute`,
    before the first delta. LLM errors of the answer occur in `deltas`."""

    def __init__(self, retrieve: RetrieveSources, llm: LLMProvider, effort: Effort = "low") -> None:
        self._retrieve = retrieve
        self._llm = llm
        self._effort = effort

    def execute(self, question: str, history: list[ChatMessage] | None = None) -> Answer:
        started = time.monotonic()
        question = check_question(question)
        recent = trim_history(history or [])
        query = self._rewrite(question, recent) if recent else question
        sources = self._retrieve.execute(query)
        log.info(
            # ascii(): the log is ASCII only, and the query is Spanish.
            "query=%s sources=%s retrieval_s=%.2f",
            ascii(query),
            ",".join(s.chunk_id[:8] for s in sources) or "-",
            time.monotonic() - started,
        )
        if not sources:
            return Answer(query, [], iter([NO_SOURCES_ANSWER]))
        request = TextRequest(
            system=ANSWER_SYSTEM,
            messages=answer_messages(question, recent, sources),
            effort=self._effort,
            max_tokens=ANSWER_MAX_TOKENS,
        )
        return Answer(query, sources, self._stream(request, started))

    def warm_up(self) -> None:
        self._retrieve.warm_up()

    def _rewrite(self, question: str, history: tuple[ChatMessage, ...]) -> str:
        response = self._llm.generate_structured(
            StructuredRequest(
                system=REWRITE_SYSTEM,
                prompt=rewrite_prompt(question, history),
                schema=REWRITE_SCHEMA,
                schema_name="standalone_query",
                effort=self._effort,
                max_tokens=REWRITE_MAX_TOKENS,
            )
        )
        return str(response.data.get("query") or "").strip() or question

    def _stream(self, request: TextRequest, started: float) -> Iterator[str]:
        yield from self._llm.stream_text(request)
        log.info("answer_s=%.2f", time.monotonic() - started)

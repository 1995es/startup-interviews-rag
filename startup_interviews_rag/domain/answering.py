"""Answer building (steps 4.1 to 4.3 of docs/answering.md): the question
checks, the history, the numbered sources, the prompts and the citation
markers. Pure logic, with no I/O.

The model gets the sources as a numbered list in the last user message
and cites them with markers such as `[2]`. The numbers start at 1 for each
answer, so the web can turn each marker into a link to its source.

Prompts are in English. The model answers in the language of the question,
which is Spanish for this corpus. Bump `ANSWER_PROMPT_VERSION` when a prompt
or the schema changes.
"""

import re
from dataclasses import asdict, dataclass
from typing import Literal

from startup_interviews_rag.domain.errors import StartupInterviewsRagError
from startup_interviews_rag.domain.timecode import hhmmss

ANSWER_PROMPT_VERSION = "ans-1"

MAX_QUESTION_CHARS = 500
# The browser sends the history, so these limits also cap the cost of a call.
MAX_HISTORY_MESSAGES = 6
MAX_HISTORY_CHARS = 2_000

MARKER = re.compile(r"\[(\d+)\]")
# A marker and the spaces in front of it: "mayo [1]." -> "mayo."
MARKER_WITH_SPACE = re.compile(r"\s*\[\d+\]")

# The answer when the index returns no chunk at all. Spanish data: "I found
# nothing about this in the indexed interviews. Try another question."
NO_SOURCES_ANSWER = (
    "No he encontrado nada sobre esto en las entrevistas indexadas. "
    "Prueba con otra pregunta sobre cómo empezar, financiar o hacer crecer una startup."
)

ANSWER_SYSTEM = """\
You answer questions about the interviews of the Itnig podcast. In this \
Spanish podcast, startup founders tell what they did and what they learned.

The last user message holds numbered sources, then the question. Each source \
is a part of one interview: a conversation between a host and a guest.

Rules:
- Use only the sources. Do not add facts about the people or the companies \
from other knowledge.
- After each statement, cite the sources that support it with their numbers \
in square brackets, for example [2] or [1][3]. Cite only numbers that exist.
- If the sources do not answer the question, say so in one or two sentences. \
Do not invent an experience. You can say which related topics the sources cover.
- Answer in the language of the question.
- When you tell an experience, name the person and the company.
- The speaker labels of a source can be wrong: a question of the host can \
appear in the turn of the guest. Attribute a statement to a person only when \
the source makes it clear.
- Keep the answer short: two to four short paragraphs, plain text, no \
headings. Use a short list only when the question asks for steps.
"""

REWRITE_SYSTEM = """\
You rewrite the last question of a conversation as one standalone search \
query. The query must make sense without the conversation: replace pronouns \
and references with the names and topics they refer to. Keep the language of \
the question. Do not answer the question.
"""

REWRITE_SCHEMA = {
    "type": "object",
    "properties": {"query": {"type": "string"}},
    "required": ["query"],
    "additionalProperties": False,
}


class QuestionError(StartupInterviewsRagError):
    """The question is empty or too long."""


@dataclass(frozen=True)
class ChatMessage:
    """One message of a conversation, as text."""

    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class Source:
    """One retrieved chunk, as the answer cites it. `text` is the
    `text_display` of the chunk: the model reads it, the web does not."""

    number: int
    chunk_id: str
    video_id: str
    episode_title: str
    published: str | None
    speaker: str | None
    company: str | None
    title: str
    start: float | None
    end: float | None
    url: str
    text: str

    def to_public_dict(self) -> dict:
        """The fields that the web shows, without the chunk text."""
        data = asdict(self)
        del data["text"]
        return data


def check_question(question: str) -> str:
    """The question without outer spaces. Raises QuestionError when it is
    empty or longer than MAX_QUESTION_CHARS."""
    text = question.strip()
    if not text:
        raise QuestionError("the question is empty")
    if len(text) > MAX_QUESTION_CHARS:
        raise QuestionError(f"the question has more than {MAX_QUESTION_CHARS} characters")
    return text


def citation_numbers(text: str) -> list[int]:
    """The numbers of the `[n]` markers, in text order. `[0]` is not a
    marker."""
    return [int(n) for n in MARKER.findall(text) if int(n) > 0]


def strip_markers(text: str) -> str:
    """The text without its `[n]` markers and the spaces in front of them."""
    return MARKER_WITH_SPACE.sub("", text)


def trim_history(messages: list[ChatMessage]) -> tuple[ChatMessage, ...]:
    """The last MAX_HISTORY_MESSAGES messages, each cut to MAX_HISTORY_CHARS.
    Assistant messages lose their markers: their numbers point to the
    sources of an earlier answer. The result starts with a user message,
    as the LLM APIs require.

    An answer that the user stopped, or that failed before its first delta,
    is an empty assistant message. The LLM APIs refuse empty content, so the
    function removes an empty message. It also removes the question of an
    empty answer, so user and assistant messages continue to alternate."""
    kept: list[ChatMessage] = []
    for message in messages:
        text = strip_markers(message.text) if message.role == "assistant" else message.text
        if not text.strip():
            if message.role == "assistant" and kept and kept[-1].role == "user":
                kept.pop()
            continue
        kept.append(ChatMessage(message.role, text[:MAX_HISTORY_CHARS]))
    recent = kept[-MAX_HISTORY_MESSAGES:]
    while recent and recent[0].role != "user":
        recent.pop(0)
    return tuple(recent)


def source_from_hit(number: int, chunk_id: str, payload: dict) -> Source:
    """A source from the payload of a chunk point (docs/indexing.md, step
    3.2). The speaker is the first entry of `speakers`: the one with the
    largest share of the words."""
    episode = payload.get("episode") or {}
    speakers = payload.get("speakers") or []
    main = speakers[0] if speakers else {}
    return Source(
        number=number,
        chunk_id=chunk_id,
        video_id=payload.get("video_id", ""),
        episode_title=episode.get("title", ""),
        published=episode.get("published"),
        speaker=main.get("name"),
        company=main.get("company"),
        title=payload.get("title") or "",
        start=payload.get("start"),
        end=payload.get("end"),
        url=payload.get("url") or episode.get("url", ""),
        text=payload.get("text_display", ""),
    )


def context_block(sources: list[Source]) -> str:
    """The numbered sources, as the model reads them."""
    return "\n\n".join(_source_block(s) for s in sources)


def answer_messages(
    question: str, history: tuple[ChatMessage, ...], sources: list[Source]
) -> tuple[ChatMessage, ...]:
    """The history, then one user message with the sources and the question."""
    last = f"Sources:\n\n{context_block(sources)}\n\nQuestion: {question}"
    return (*history, ChatMessage("user", last))


def rewrite_prompt(question: str, history: tuple[ChatMessage, ...]) -> str:
    """The conversation and the last question, for the query rewrite."""
    lines = [f"{m.role.capitalize()}: {m.text}" for m in history]
    conversation = "\n".join(lines)
    return f"Conversation:\n{conversation}\n\nLast question: {question}"


def _source_block(source: Source) -> str:
    who = source.speaker or "Unknown speaker"
    if source.company:
        who = f"{who} ({source.company})"
    year = f" ({source.published[:4]})" if source.published else ""
    minute = f" · {hhmmss(source.start)}" if source.start is not None else ""
    header = f"[{source.number}] {who} · «{source.episode_title}»{year}{minute}"
    return f"{header}\nTopic: {source.title}\n{source.text}"

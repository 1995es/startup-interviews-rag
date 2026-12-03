"""Answer building: sources from payloads, prompts, history and markers."""

import pytest

from startup_interviews_rag.domain.answering import (
    MAX_HISTORY_CHARS,
    MAX_QUESTION_CHARS,
    ChatMessage,
    QuestionError,
    answer_messages,
    check_question,
    citation_numbers,
    context_block,
    rewrite_prompt,
    source_from_hit,
    strip_markers,
    trim_history,
)


def payload(**overrides) -> dict:
    data = {
        "type": "chunk",
        "video_id": "yOLw6ncCJwY",
        "episode": {
            "title": "Alquiler de barcos con Octavi Uyà de Nautal - Podcast 121",
            "published": "2020-01-07",
            "url": "https://www.youtube.com/watch?v=yOLw6ncCJwY",
        },
        "start": 499.853,
        "url": "https://www.youtube.com/watch?v=yOLw6ncCJwY&t=496s",
        "speakers": [
            {"label": "SPEAKER_01", "name": "Octavi Uyà", "company": "Nautal", "share": 0.8},
            {"label": "SPEAKER_02", "name": "Bernat Farrero", "company": "Itnig", "share": 0.2},
        ],
        "title": "Lanzamiento con MVP en un mes",
        "text_display": "Octavi Uyà (Nautal): En un mes teníamos la plataforma.",
    }
    data.update(overrides)
    return data


def test_source_takes_the_speaker_with_the_largest_share_and_the_payload_url():
    source = source_from_hit(2, "id-2", payload())

    assert (source.number, source.chunk_id, source.video_id) == (2, "id-2", "yOLw6ncCJwY")
    assert (source.speaker, source.company) == ("Octavi Uyà", "Nautal")
    assert source.url.endswith("&t=496s")
    assert source.start == 499.853
    assert "text" not in source.to_public_dict()


def test_source_without_start_uses_the_episode_url():
    source = source_from_hit(1, "id-1", payload(start=None, url=None))

    assert source.start is None
    assert source.url == "https://www.youtube.com/watch?v=yOLw6ncCJwY"


def test_source_without_speakers_has_no_speaker():
    source = source_from_hit(1, "id-1", payload(speakers=[]))

    assert source.speaker is None and source.company is None


def test_context_block_holds_each_number_and_text():
    sources = [source_from_hit(n, f"id-{n}", payload()) for n in (1, 2)]
    block = context_block(sources)

    assert block.startswith("[1] Octavi Uyà (Nautal) · «Alquiler de barcos")
    assert "(2020) · 00:08:19" in block
    assert "[2] Octavi Uyà" in block
    assert block.count("En un mes teníamos la plataforma.") == 2


def test_answer_messages_put_sources_and_question_in_the_last_user_message():
    history = (ChatMessage("user", "¿Qué es Nautal?"), ChatMessage("assistant", "Un marketplace."))
    sources = [source_from_hit(1, "id-1", payload())]

    messages = answer_messages("¿Cuántos barcos?", history, sources)

    assert messages[:2] == history
    assert messages[-1].role == "user"
    assert messages[-1].text.startswith("Sources:\n\n[1] ")
    assert messages[-1].text.endswith("Question: ¿Cuántos barcos?")


def test_trim_history_keeps_the_last_six_messages_in_order():
    messages = [ChatMessage("user" if i % 2 == 0 else "assistant", f"m{i}") for i in range(10)]

    assert [m.text for m in trim_history(messages)] == ["m4", "m5", "m6", "m7", "m8", "m9"]


def test_trim_history_starts_with_a_user_message():
    messages = [ChatMessage("assistant", "a0"), ChatMessage("user", "u1")]

    assert [m.text for m in trim_history(messages)] == ["u1"]


def test_trim_history_cuts_long_messages():
    [message] = trim_history([ChatMessage("user", "x" * 10_000)])

    assert len(message.text) == MAX_HISTORY_CHARS


def test_trim_history_removes_markers_from_assistant_messages_only():
    messages = [ChatMessage("user", "¿Y [1]?"), ChatMessage("assistant", "Empezaron en mayo [1].")]

    assert [m.text for m in trim_history(messages)] == ["¿Y [1]?", "Empezaron en mayo."]


def test_trim_history_removes_an_empty_answer_and_its_question():
    # A stopped answer: the browser sends the assistant message with no text.
    messages = [
        ChatMessage("user", "u1"),
        ChatMessage("assistant", "a1 [1]"),
        ChatMessage("user", "u2"),
        ChatMessage("assistant", ""),
    ]

    assert [m.text for m in trim_history(messages)] == ["u1", "a1"]


def test_trim_history_removes_an_answer_with_markers_only():
    messages = [ChatMessage("user", "u1"), ChatMessage("assistant", " [1][2] ")]

    assert trim_history(messages) == ()


def test_trim_history_counts_the_limit_after_it_removes_empty_messages():
    messages = [ChatMessage("user" if i % 2 == 0 else "assistant", f"m{i}") for i in range(8)]
    messages += [ChatMessage("user", "u"), ChatMessage("assistant", "")]

    assert [m.text for m in trim_history(messages)] == ["m2", "m3", "m4", "m5", "m6", "m7"]


def test_check_question_accepts_the_limit_and_strips_spaces():
    question = "x" * MAX_QUESTION_CHARS

    assert check_question(f"  {question} ") == question


@pytest.mark.parametrize("question", ["x" * (MAX_QUESTION_CHARS + 1), "   ", ""])
def test_check_question_rejects_long_or_empty_questions(question):
    with pytest.raises(QuestionError):
        check_question(question)


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("Lo cuenta en [2] y [5].", [2, 5]),
        ("[1][2]", [1, 2]),
        ("Paso [a] y [0].", []),
        ("[ 1 ]", []),
    ],
)
def test_citation_numbers(text, numbers):
    assert citation_numbers(text) == numbers


def test_strip_markers_removes_markers_and_their_spaces():
    assert strip_markers("Empezaron en mayo [1]. Luego [2][3] crecieron.") == (
        "Empezaron en mayo. Luego crecieron."
    )


def test_rewrite_prompt_holds_the_conversation_and_the_question():
    history = (ChatMessage("user", "¿Cómo empezó Nautal?"), ChatMessage("assistant", "Con PR."))

    prompt = rewrite_prompt("¿Y cuánto les costó?", history)

    assert "User: ¿Cómo empezó Nautal?\nAssistant: Con PR." in prompt
    assert prompt.endswith("Last question: ¿Y cuánto les costó?")

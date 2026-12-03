import json
from pathlib import Path

import pytest

from startup_interviews_rag.domain.answering import Source
from startup_interviews_rag.utils.evaluate_retrieval import (
    EvaluationError,
    Question,
    first_hit_rank,
    parse_questions,
    summarize,
)

QUESTION = Question("q1", "¿Cómo?", "vid", 500.0, "fact")


def source(start, end, video_id="vid") -> Source:
    return Source(1, "c", video_id, "", None, None, None, "", start, end, "", "")


def test_second_in_the_first_chunk_is_a_hit_at_rank_one():
    assert first_hit_rank([source(450, 520), source(0, 100)], QUESTION) == 1


def test_second_20_s_after_the_third_chunk_is_a_hit_at_rank_three():
    sources = [source(0, 100), source(100, 200), source(400, 480)]
    assert first_hit_rank(sources, QUESTION) == 3


def test_right_video_two_minutes_away_is_a_miss():
    assert first_hit_rank([source(560, 620), source(300, 380)], QUESTION) is None


def test_other_video_at_the_same_second_is_a_miss():
    assert first_hit_rank([source(450, 520, video_id="other")], QUESTION) is None


def test_ranks_one_two_and_a_miss_give_an_mrr_of_one_half():
    totals = summarize([1, 2, None], k=8)
    assert totals["mrr"] == pytest.approx(0.5)
    assert totals["hit@1"] == pytest.approx(1 / 3)
    assert totals["hit@3"] == totals["hit@8"] == pytest.approx(2 / 3)


def test_entry_without_second_names_its_id():
    with pytest.raises(EvaluationError, match="q7: missing second"):
        parse_questions([{"id": "q7", "question": "x", "video_id": "v", "kind": "fact"}])


def test_the_versioned_questions_file_is_valid():
    path = Path(__file__).parents[2] / "evaluation" / "questions.json"
    questions = parse_questions(json.loads(path.read_text(encoding="utf-8")))
    assert 30 <= len(questions) <= 50
    assert sum(q.kind == "attribution" for q in questions) >= 5
    assert len({q.id for q in questions}) == len(questions)

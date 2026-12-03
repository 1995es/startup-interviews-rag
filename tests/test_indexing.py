import ast
from pathlib import Path

import pytest

from startup_interviews_rag.domain import indexing
from startup_interviews_rag.domain.indexing import (
    DENSE_TEXT,
    QUESTIONS,
    SPARSE,
    Embedding,
    SparseVector,
    chunk_payload,
    embedding_input,
    embedding_texts,
    episode_points,
)


def chunk(id_: str, questions: list[str], header: str = "H", text_embed: str = "T") -> dict:
    return {
        "id": id_,
        "from": "t001",
        "to": "t002",
        "unit_type": "anecdota",
        "title": "Título",
        "summary": "Resumen.",
        "raw_tags": ["primeros clientes"],
        "questions": questions,
        "start": 1.0,
        "end": 9.5,
        "url": "https://www.youtube.com/watch?v=vid&t=0s",
        "speakers": [{"label": "SPEAKER_00", "name": "Ana", "share": 1.0}],
        "header": header,
        "text_display": "Ana: Hola.",
        "text_embed": text_embed,
        "word_count": 1,
        "prev_id": None,
        "next_id": "c2",
    }


def document(*chunks: dict) -> dict:
    return {
        "video_id": "vid",
        "segmentation": {"provider": "fake", "model": "m", "prompt_version": "seg-2"},
        "episode": {
            "title": "Episodio",
            "published": "2020-01-07",
            "url": "https://www.youtube.com/watch?v=vid",
            "episode_summary": "Ana entrevista a Luis.",
        },
        "chunks": list(chunks),
    }


def embedding(value: float) -> Embedding:
    return Embedding([value, value], SparseVector([int(value)], [value]))


def test_embedding_input_is_the_header_a_blank_line_and_the_text():
    assert embedding_input(chunk("c1", [], header="H", text_embed="T")) == "H\n\nT"


def test_embedding_input_without_header_is_the_text_alone():
    assert embedding_input(chunk("c1", [], header="", text_embed="T")) == "T"


def test_payload_drops_the_ingestion_fields_and_adds_the_episode_fields():
    source = chunk("c1", ["¿Q?"])
    payload = chunk_payload(document(source), source)
    for key in ("id", "from", "to", "word_count"):
        assert key not in payload
    assert payload["type"] == "chunk"
    assert payload["video_id"] == "vid"
    assert payload["episode"] == {
        "title": "Episodio",
        "published": "2020-01-07",
        "url": "https://www.youtube.com/watch?v=vid",
    }
    assert payload["segmentation"] == {"provider": "fake", "model": "m", "prompt_version": "seg-2"}
    for key, value in source.items():
        if key not in ("id", "from", "to", "word_count"):
            assert payload[key] == value


def test_texts_are_the_chunk_inputs_then_every_question():
    doc = document(chunk("c1", ["q1", "q2"]), chunk("c2", []), chunk("c3", ["q3"]))
    assert embedding_texts(doc) == ["H\n\nT", "H\n\nT", "H\n\nT", "q1", "q2", "q3"]


def test_points_regroup_the_vectors_by_position():
    doc = document(chunk("c1", ["q1", "q2", "q3"]), chunk("c2", []))
    # c1, c2, then the three questions of c1
    points = episode_points(doc, [embedding(v) for v in (1, 2, 3, 4, 5)])

    assert [p.id for p in points] == ["c1", "c2"]
    first, second = points
    assert first.vectors[DENSE_TEXT] == [1, 1]
    assert first.vectors[SPARSE] == SparseVector([1], [1])
    assert first.vectors[QUESTIONS] == [[3, 3], [4, 4], [5, 5]]
    assert second.vectors[DENSE_TEXT] == [2, 2]


def test_a_chunk_without_questions_has_no_questions_vector():
    [point] = episode_points(document(chunk("c1", [])), [embedding(1)])
    assert set(point.vectors) == {DENSE_TEXT, SPARSE}


def test_the_point_id_is_the_chunk_id():
    chunk_id = "a025afcc-98bc-5248-976c-dcacaf613113"
    [point] = episode_points(document(chunk(chunk_id, [])), [embedding(1)])
    assert point.id == chunk_id


def test_a_wrong_embedding_count_raises():
    with pytest.raises(ValueError):
        episode_points(document(chunk("c1", ["q1"])), [embedding(1)])


def test_the_module_imports_only_the_standard_library():
    tree = ast.parse(Path(indexing.__file__).read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported <= {"dataclasses", "typing", "collections", "startup_interviews_rag"}

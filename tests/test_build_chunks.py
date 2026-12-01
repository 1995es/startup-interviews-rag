import pytest

from fakes import MemoryChunkRepository, MemoryLLMInputRepository, MemorySegmentationRepository
from startup_interviews_rag.application.ports.repositories import StorageError
from startup_interviews_rag.application.use_cases.build_chunks import BuildChunks
from startup_interviews_rag.domain.numbering import build_llm_input
from startup_interviews_rag.domain.transcript import Turn
from startup_interviews_rag.domain.video import VideoMeta

WORDS = " ".join(["palabra"] * 50) + "."
LLM_INPUT = build_llm_input(
    VideoMeta(id="vid", title="Episodio", published="2020-01-07"),
    [
        Turn("Hola.", "SPEAKER_00", 0, 1),
        Turn(WORDS, "SPEAKER_01", 1, 20),
        Turn(WORDS, "SPEAKER_00", 20, 40),
    ],
    150,
)
SPEAKERS = [
    {"label": "SPEAKER_00", "name": "Ana", "role": "anfitrión", "company": None},
    {"label": "SPEAKER_01", "name": "Luis", "role": "invitado", "company": "Acme"},
]


def unit(from_id: str, to_id: str, type_: str) -> dict:
    return {
        "from": from_id,
        "to": to_id,
        "type": type_,
        "title": "Título",
        "summary": "Resumen.",
        "raw_tags": [],
        "questions": [],
    }


# Valid: a filler greeting, then one 100-word anecdote.
RESPONSE = {
    "speakers": SPEAKERS,
    "units": [unit("t001", "t001", "relleno"), unit("t002", "t003", "anecdota")],
    "glossary": [],
    "episode_summary": "Ana entrevista a Luis.",
}
RECORD = {
    "video_id": "vid",
    "provider": "fake",
    "model": "fake-model",
    "prompt_version": "seg-2",
    "segmenter": "llm",
    "response": RESPONSE,
}


def make(record: dict | None = RECORD, llm_input=LLM_INPUT):
    segments = MemorySegmentationRepository()
    if record is not None:
        segments.save("vid", record)
    llm_inputs = MemoryLLMInputRepository(*([llm_input] if llm_input else []))
    chunks = MemoryChunkRepository()
    return BuildChunks(llm_inputs, segments, chunks), chunks


def test_saves_one_chunk_per_non_filler_unit():
    use_case, chunks = make()
    result = use_case.execute("vid")
    assert (result.status, result.chunks) == ("chunked", 1)

    document = chunks.items["vid"]
    assert document["video_id"] == "vid"
    assert document["segmentation"] == {
        "provider": "fake",
        "model": "fake-model",
        "prompt_version": "seg-2",
    }
    assert document["episode"] == {
        "title": "Episodio",
        "published": "2020-01-07",
        "url": "https://www.youtube.com/watch?v=vid",
        "episode_summary": "Ana entrevista a Luis.",
    }
    [chunk] = document["chunks"]
    assert (chunk["from"], chunk["to"], chunk["start"], chunk["end"]) == ("t002", "t003", 1, 40)
    assert chunk["header"] == "Luis (Acme) · «Episodio» (2020)\nResumen."


def test_records_written_before_validation_existed_are_chunked():
    record = {k: v for k, v in RECORD.items() if k != "segmenter"}
    use_case, chunks = make(record)
    assert use_case.execute("vid").status == "chunked"
    assert "vid" in chunks.items


def test_a_fallback_segmentation_is_skipped_and_loses_its_old_chunks():
    use_case, chunks = make({**RECORD, "segmenter": "deterministic"})
    chunks.save("vid", {"chunks": ["stale"]})
    result = use_case.execute("vid")
    assert (result.status, result.chunks) == ("fallback", 0)
    assert "vid" not in chunks.items


def test_a_segmentation_that_no_longer_validates_is_skipped_and_loses_its_old_chunks():
    response = {**RESPONSE, "units": [unit("t002", "t003", "anecdota")]}
    use_case, chunks = make({**RECORD, "response": response})
    chunks.save("vid", {"chunks": ["stale"]})
    result = use_case.execute("vid")
    assert result.status == "invalid"
    assert result.errors == ["not covered by any unit: t001"]
    assert "vid" not in chunks.items


def test_episodes_are_the_segmented_ones():
    use_case, _ = make()
    assert use_case.episodes() == ["vid"]


def test_an_unknown_episode_raises():
    use_case, _ = make(record=None)
    with pytest.raises(StorageError, match="no segmentation"):
        use_case.execute("vid")


def test_a_segmented_episode_without_its_numbered_input_raises():
    use_case, _ = make(llm_input=None)
    with pytest.raises(StorageError, match="no LLM input"):
        use_case.execute("vid")

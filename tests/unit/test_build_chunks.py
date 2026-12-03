from fakes import MemoryChunkRepository
from startup_interviews_rag.application.use_cases.build_chunks import BuildChunks
from startup_interviews_rag.application.use_cases.segment_episode import Segmentation
from startup_interviews_rag.domain.numbering import number_transcript
from startup_interviews_rag.domain.transcript import Turn
from startup_interviews_rag.domain.video import VideoMeta

WORDS = " ".join(["palabra"] * 50) + "."
NUMBERED = number_transcript(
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
    "response": RESPONSE,
    "validation_errors": [],
}


def make():
    chunks = MemoryChunkRepository()
    return BuildChunks(chunks), chunks


def test_saves_one_chunk_per_non_filler_unit():
    use_case, chunks = make()
    result = use_case.execute(Segmentation(NUMBERED, RECORD))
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


def test_a_segmentation_with_validation_errors_is_not_cut_and_loses_its_old_chunks():
    errors = ["not covered by any unit: t001"]
    use_case, chunks = make()
    chunks.save("vid", {"chunks": ["stale"]})
    result = use_case.execute(Segmentation(NUMBERED, {**RECORD, "validation_errors": errors}))
    assert (result.status, result.errors) == ("invalid", errors)
    assert "vid" not in chunks.items

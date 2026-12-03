import pytest

from fakes import (
    FakeLLMProvider,
    MemoryChunkRepository,
    MemoryMetadataRepository,
    MemoryNumberedTranscriptRepository,
    MemorySegmentationRepository,
    MemoryTranscriptRepository,
)
from startup_interviews_rag.application.ports.llm import LLMError
from startup_interviews_rag.application.use_cases.build_chunks import BuildChunks
from startup_interviews_rag.application.use_cases.ingest_episode import IngestEpisode
from startup_interviews_rag.application.use_cases.segment_episode import SegmentEpisode
from startup_interviews_rag.domain.transcript import Turn
from startup_interviews_rag.domain.video import VideoMeta

WORDS = " ".join(["palabra"] * 50) + "."
TURNS = [
    Turn("Hola.", "SPEAKER_00", 0, 1),
    Turn(WORDS, "SPEAKER_01", 1, 20),
    Turn(WORDS, "SPEAKER_00", 20, 40),
]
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
# Invalid: t001 is not covered by any unit.
INVALID = {**RESPONSE, "units": [unit("t002", "t003", "anecdota")]}


def make(llm: FakeLLMProvider, transcripts: MemoryTranscriptRepository | None = None):
    numbered = MemoryNumberedTranscriptRepository()
    segments = MemorySegmentationRepository()
    chunks = MemoryChunkRepository()
    use_case = IngestEpisode(
        SegmentEpisode(
            llm,
            MemoryMetadataRepository(VideoMeta(id="vid", title="Episodio")),
            transcripts or MemoryTranscriptRepository(vid=TURNS),
            numbered,
            segments,
        ),
        BuildChunks(chunks),
    )
    return use_case, segments, chunks


def test_segments_then_chunks_an_episode():
    llm = FakeLLMProvider(RESPONSE)
    use_case, segments, chunks = make(llm)
    assert use_case.episodes() == ["vid"]

    result = use_case.execute("vid")

    assert (result.status, result.chunks) == ("chunked", 1)
    assert segments.items["vid"]["validation_errors"] == []
    assert [c["from"] for c in chunks.items["vid"]["chunks"]] == ["t002"]
    assert len(llm.requests) == 1


def test_a_second_run_rebuilds_the_chunks_from_the_cache():
    llm = FakeLLMProvider(RESPONSE)
    use_case, _, chunks = make(llm)
    use_case.execute("vid")
    del chunks.items["vid"]

    assert use_case.execute("vid").status == "chunked"
    assert "vid" in chunks.items
    assert len(llm.requests) == 1


def test_an_episode_that_fails_validation_twice_gets_no_chunks():
    use_case, segments, chunks = make(FakeLLMProvider(INVALID))
    result = use_case.execute("vid")
    assert (result.status, result.errors) == ("invalid", ["not covered by any unit: t001"])
    assert segments.items["vid"]["validation_errors"] == result.errors
    assert "vid" not in chunks.items


def test_a_segmentation_that_raises_drops_chunks_cut_from_an_older_transcript():
    transcripts = MemoryTranscriptRepository(vid=TURNS)
    llm = FakeLLMProvider([RESPONSE, LLMError("rate limit")])
    use_case, _, chunks = make(llm, transcripts)
    assert use_case.execute("vid").status == "chunked"

    # Transcribed again: the cached response no longer covers t004, and the
    # retry that would fix it fails.
    transcripts.items["vid"] = [*TURNS, Turn(WORDS, "SPEAKER_01", 40, 60)]
    with pytest.raises(LLMError):
        use_case.execute("vid")
    assert len(llm.requests) == 2
    assert "vid" not in chunks.items

import pytest

from fakes import (
    FakeLLMProvider,
    MemoryMetadataRepository,
    MemoryNumberedTranscriptRepository,
    MemorySegmentationRepository,
    MemoryTranscriptRepository,
)
from startup_interviews_rag.application.ports.llm import LLMError
from startup_interviews_rag.application.ports.repositories import StorageError
from startup_interviews_rag.application.use_cases.segment_episode import SegmentEpisode
from startup_interviews_rag.domain.numbering import number_transcript
from startup_interviews_rag.domain.segmentation import PROMPT_VERSION, SYSTEM_PROMPT
from startup_interviews_rag.domain.transcript import Turn
from startup_interviews_rag.domain.video import VideoMeta

META = VideoMeta(id="vid")
TURNS = [Turn("Hola.", "SPEAKER_01", 0, 1), Turn("Adiós.", "SPEAKER_00", 1, 2)]
NUMBERED = number_transcript(META, TURNS, 150)
SPEAKERS = [{"label": "SPEAKER_00"}, {"label": "SPEAKER_01"}]
# Valid: one filler unit (exempt from the size limit) covering both turns.
RESPONSE = {
    "speakers": SPEAKERS,
    "units": [{"from": "t001", "to": "t002", "type": "relleno"}],
    "glossary": [],
    "episode_summary": "x",
}
# Invalid: t002 is not covered by any unit.
INVALID = {**RESPONSE, "units": [{"from": "t001", "to": "t001", "type": "relleno"}]}


def episode(llm, segments, numbered_transcripts=None, metas=(META,), **transcripts):
    return SegmentEpisode(
        llm,
        MemoryMetadataRepository(*metas),
        MemoryTranscriptRepository(**(transcripts or {"vid": TURNS})),
        numbered_transcripts or MemoryNumberedTranscriptRepository(),
        segments,
    )


def make(llm=None):
    llm = llm or FakeLLMProvider(RESPONSE)
    segments = MemorySegmentationRepository()
    return episode(llm, segments), llm, segments


def test_numbers_the_transcript_and_saves_the_numbered_transcript():
    numbered_transcripts = MemoryNumberedTranscriptRepository()
    use_case = episode(
        FakeLLMProvider(RESPONSE), MemorySegmentationRepository(), numbered_transcripts
    )
    assert use_case.episodes() == ["vid"]
    assert use_case.execute("vid").numbered == NUMBERED
    assert numbered_transcripts.items["vid"] == NUMBERED
    assert NUMBERED.prompt.endswith(
        "[t001 00:00:00 SPEAKER_01] Hola.\n[t002 00:00:01 SPEAKER_00] Adiós.\n"
    )


def test_calls_the_llm_once_and_stores_the_validated_record():
    use_case, llm, segments = make()
    record = use_case.execute("vid", effort="medium").record

    [request] = llm.requests
    assert request.system == SYSTEM_PROMPT
    assert request.prompt == NUMBERED.prompt
    assert request.suffix is None and request.effort == "medium"
    labels = request.schema["properties"]["speakers"]["items"]["properties"]["label"]
    assert labels["enum"] == ["SPEAKER_00", "SPEAKER_01"]

    assert segments.items["vid"] == record
    assert record["provider"] == "fake" and record["model"] == "fake-model"
    assert record["prompt_version"] == PROMPT_VERSION
    assert record["response"] == RESPONSE
    assert record["usage"]["cache_read_input_tokens"] == 5
    assert record["attempt"] == 1
    assert record["validation_errors"] == []


def test_cached_record_skips_the_llm_unless_forced():
    use_case, llm, _ = make()
    first = use_case.execute("vid").record
    assert use_case.execute("vid").record == first
    assert len(llm.requests) == 1
    use_case.execute("vid", force=True)
    assert len(llm.requests) == 2


def test_cache_is_keyed_on_model():
    use_case, _, segments = make()
    use_case.execute("vid")
    other = FakeLLMProvider(RESPONSE, model="other-model")
    episode(other, segments).execute("vid")
    assert len(other.requests) == 1


def test_cache_is_keyed_on_prompt_version():
    use_case, llm, segments = make()
    use_case.execute("vid")
    segments.items["vid"]["prompt_version"] = "old"
    use_case.execute("vid")
    assert len(llm.requests) == 2
    assert segments.items["vid"]["prompt_version"] == PROMPT_VERSION


def test_cache_is_keyed_on_max_turn_words():
    use_case, llm, segments = make()
    assert use_case.execute("vid").record["max_turn_words"] == 150
    use_case.execute("vid", max_turn_words=40)
    assert len(llm.requests) == 2
    assert segments.items["vid"]["max_turn_words"] == 40


def test_a_record_without_max_turn_words_counts_as_the_default():
    use_case, llm, segments = make()
    use_case.execute("vid")
    del segments.items["vid"]["max_turn_words"]
    use_case.execute("vid")
    assert len(llm.requests) == 1


def test_an_invalid_response_is_retried_once_with_its_errors():
    use_case, llm, segments = make(FakeLLMProvider([INVALID, RESPONSE]))
    record = use_case.execute("vid").record

    first, retry = llm.requests
    assert first.suffix is None
    assert "- not covered by any unit: t002" in retry.suffix
    assert '"to": "t001"' in retry.suffix  # the previous response
    assert retry.prompt == NUMBERED.prompt  # cacheable prefix unchanged

    assert segments.items["vid"] == record
    assert record["response"] == RESPONSE and record["attempt"] == 2
    assert record["first_attempt_errors"] == ["not covered by any unit: t002"]
    assert record["validation_errors"] == []


def test_failing_twice_is_final_without_more_calls():
    use_case, llm, segments = make(FakeLLMProvider(INVALID))
    record = use_case.execute("vid").record

    assert len(llm.requests) == 2
    assert segments.items["vid"] == record
    assert record["attempt"] == 2
    assert record["validation_errors"] == ["not covered by any unit: t002"]
    assert record["first_attempt_errors"] == ["not covered by any unit: t002"]

    assert use_case.execute("vid").record == record  # cached: the failure is final
    assert len(llm.requests) == 2


def test_a_failed_retry_call_keeps_the_paid_first_attempt_for_the_next_run():
    use_case, _, segments = make(FakeLLMProvider([INVALID, LLMError("overloaded")]))
    with pytest.raises(LLMError):
        use_case.execute("vid")
    saved = segments.items["vid"]
    assert saved["attempt"] == 1 and saved["response"] == INVALID

    llm = FakeLLMProvider(RESPONSE)
    record = episode(llm, segments).execute("vid").record
    [retry] = llm.requests  # only the retry: the paid first attempt is not repeated
    assert "- not covered by any unit: t002" in retry.suffix
    assert record["attempt"] == 2 and record["validation_errors"] == []


def test_a_cached_record_from_before_validation_gains_its_fields_without_a_call():
    use_case, llm, segments = make()
    use_case.execute("vid")
    legacy = dict(segments.items["vid"])
    del legacy["validation_errors"]
    segments.items["vid"] = legacy

    record = use_case.execute("vid").record
    assert len(llm.requests) == 1
    assert segments.items["vid"] == record
    assert record["validation_errors"] == []


def test_errors_propagate_as_domain_errors():
    use_case, _, segments = make(FakeLLMProvider(error="model refusal"))
    with pytest.raises(LLMError):
        use_case.execute("vid")
    assert segments.items == {}
    with pytest.raises(StorageError, match="no transcript"):
        use_case.execute("missing")


def test_missing_metadata_raises_before_calling_the_llm():
    llm = FakeLLMProvider(RESPONSE)
    with pytest.raises(StorageError, match="no metadata"):
        episode(llm, MemorySegmentationRepository(), metas=()).execute("vid")
    assert llm.requests == []

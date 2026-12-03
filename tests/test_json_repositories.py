import json

import pytest

from startup_interviews_rag.application.ports.repositories import StorageError
from startup_interviews_rag.domain.numbering import number_transcript
from startup_interviews_rag.domain.transcript import Turn
from startup_interviews_rag.domain.video import VideoMeta
from startup_interviews_rag.infrastructure.persistence.json_repositories import (
    FileNumberedTranscriptRepository,
    JsonChunkRepository,
    JsonMetadataRepository,
    JsonSegmentationRepository,
    JsonTranscriptRepository,
)

TURNS = [Turn("Hola, ¿qué tal?", "SPEAKER_00", 0.0, 1.5), Turn("Bien.", None, 1.5, 2.0)]
META = VideoMeta(id="vid", title="Título", upload_date="20200107", published="2020-01-07")


def test_transcript_round_trip_keeps_non_ascii_text(tmp_path):
    repo = JsonTranscriptRepository(tmp_path / "transcripts")
    assert repo.get("vid") is None
    repo.save("vid", TURNS)
    assert repo.get("vid") == TURNS
    assert "¿qué tal?" in (tmp_path / "transcripts/vid.json").read_text(encoding="utf-8")


def test_transcript_ids_skip_the_notebook_variants(tmp_path):
    repo = JsonTranscriptRepository(tmp_path)
    assert repo.list_ids() == []
    repo.save("b-id", TURNS)
    repo.save("a_id", TURNS)
    (tmp_path / "a_id.overlapping.json").write_text("[]", encoding="utf-8")
    (tmp_path / "a_id.overlapping.segments.json").write_text("[]", encoding="utf-8")
    assert repo.list_ids() == ["a_id", "b-id"]


def test_transcript_with_the_wrong_shape_raises(tmp_path):
    (tmp_path / "vid.json").write_text('{"text": "x"}', encoding="utf-8")
    with pytest.raises(StorageError):
        JsonTranscriptRepository(tmp_path).get("vid")


def test_invalid_json_raises_storage_error(tmp_path):
    (tmp_path / "vid.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(StorageError):
        JsonMetadataRepository(tmp_path).get("vid")


def test_metadata_round_trip(tmp_path):
    repo = JsonMetadataRepository(tmp_path)
    repo.save(META)
    assert repo.get("vid") == META


def test_numbered_transcript_writes_the_prompt_and_every_id(tmp_path):
    numbered = number_transcript(META, TURNS, 150)
    location = FileNumberedTranscriptRepository(tmp_path).save(numbered)
    assert location == str(tmp_path / "vid.txt")
    assert (tmp_path / "vid.txt").read_text(encoding="utf-8") == numbered.prompt
    data = json.loads((tmp_path / "vid.json").read_text(encoding="utf-8"))
    assert data["units"] == [u.to_dict() for u in numbered.units]


def test_segmentation_round_trip(tmp_path):
    repo = JsonSegmentationRepository(tmp_path)
    record = {"video_id": "vid", "response": {"units": []}}
    repo.save("vid", record)
    assert repo.get("vid") == record


def test_chunks_round_trip_and_delete(tmp_path):
    repo = JsonChunkRepository(tmp_path / "chunks")
    document = {"video_id": "vid", "chunks": [{"text_display": "Ana: ¿Qué tal?"}]}
    repo.save("vid", document)
    assert repo.get("vid") == document
    repo.delete("vid")
    assert repo.get("vid") is None
    repo.delete("vid")  # nothing stored: no error


def test_chunk_ids_are_the_file_names_in_order(tmp_path):
    repo = JsonChunkRepository(tmp_path)
    repo.save("b", {"chunks": []})
    repo.save("a", {"chunks": []})
    assert repo.list_ids() == ["a", "b"]


def test_chunk_ids_of_a_missing_folder_are_empty(tmp_path):
    assert JsonChunkRepository(tmp_path / "missing").list_ids() == []

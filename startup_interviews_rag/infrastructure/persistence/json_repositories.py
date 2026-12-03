"""File-system repositories: one JSON file per video in a folder."""

import json
from pathlib import Path

from startup_interviews_rag.application.ports.repositories import (
    ChunkRepository,
    MetadataRepository,
    NumberedTranscriptRepository,
    SegmentationRepository,
    StorageError,
    TranscriptRepository,
)
from startup_interviews_rag.domain.numbering import NumberedTranscript
from startup_interviews_rag.domain.transcript import Turn
from startup_interviews_rag.domain.video import VideoMeta


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except json.JSONDecodeError as exc:
        raise StorageError(f"{path} is not valid JSON: {exc}") from exc


def _write_json(path: Path, data) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return str(path)


class JsonTranscriptRepository(TranscriptRepository):
    """<dir>/<key>.json holding the flat list [{text, speaker, start, end}].

    `list_ids()` skips stems with a dot: YouTube ids never have one, and the
    Colab notebook saves its variants next to them (<id>.<variant>.json)."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def get(self, key: str) -> list[Turn] | None:
        path = self._dir / f"{key}.json"
        data = _read_json(path)
        if data is None:
            return None
        if not isinstance(data, list):
            raise StorageError(
                f"{path}: expected the list [{{text, speaker, start, end}}] "
                "written by transcribe.py."
            )
        return [Turn.from_dict(row) for row in data]

    def save(self, key: str, turns: list[Turn]) -> str:
        return _write_json(self._dir / f"{key}.json", [t.to_dict() for t in turns])

    def list_ids(self) -> list[str]:
        return sorted(p.stem for p in self._dir.glob("*.json") if "." not in p.stem)


class JsonMetadataRepository(MetadataRepository):
    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def get(self, video_id: str) -> VideoMeta | None:
        data = _read_json(self._dir / f"{video_id}.json")
        return None if data is None else VideoMeta.from_dict(data)

    def save(self, meta: VideoMeta) -> str:
        return _write_json(self._dir / f"{meta.id}.json", meta.to_dict())


class FileNumberedTranscriptRepository(NumberedTranscriptRepository):
    """<id>.txt is the prompt as sent; <id>.json has the meta and every
    cuttable ID with its original text."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def save(self, numbered: NumberedTranscript) -> str:
        self._dir.mkdir(parents=True, exist_ok=True)
        txt = self._dir / f"{numbered.video_id}.txt"
        txt.write_text(numbered.prompt, encoding="utf-8")
        _write_json(
            self._dir / f"{numbered.video_id}.json",
            {
                "video_id": numbered.video_id,
                "meta": numbered.meta.to_dict(),
                "units": [u.to_dict() for u in numbered.units],
            },
        )
        return str(txt)


class JsonSegmentationRepository(SegmentationRepository):
    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def get(self, video_id: str) -> dict | None:
        return _read_json(self._dir / f"{video_id}.json")

    def save(self, video_id: str, record: dict) -> str:
        return _write_json(self._dir / f"{video_id}.json", record)


class JsonChunkRepository(ChunkRepository):
    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def get(self, video_id: str) -> dict | None:
        return _read_json(self._dir / f"{video_id}.json")

    def save(self, video_id: str, document: dict) -> str:
        return _write_json(self._dir / f"{video_id}.json", document)

    def delete(self, video_id: str) -> None:
        (self._dir / f"{video_id}.json").unlink(missing_ok=True)

    def list_ids(self) -> list[str]:
        return sorted(p.stem for p in self._dir.glob("*.json"))

"""Chunk building (steps 2.4-2.6 of docs/llm-ingestion.md): a validated
segmentation plus the numbered transcript it was made from -> the chunks that get
embedded. Deterministic, with no LLM calls.

Each non-filler unit becomes one chunk, cut from the original IDs:

    text_display  one line per speaker run: "Octavi Uyà (Nautal): ..."
    text_embed    the same runs without labels
    start, end    seconds; sentence IDs are interpolated within their turn
    url           the video, a few seconds before `start`
    header        who speaks, the episode and its year, then the unit summary

The glossary fixes both texts. The response is assumed to pass
`validate_segmentation()`: ranges that exist, cover everything and follow
the transcript order.
"""

import math
import re
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from itertools import groupby

from startup_interviews_rag.domain.numbering import IdUnit, NumberedTranscript
from startup_interviews_rag.domain.segmentation import GUEST
from startup_interviews_rag.domain.validation import FILLER
from startup_interviews_rag.domain.video import VideoMeta

# Chunk IDs become Qdrant point IDs: changing this namespace, or the string
# hashed in `chunk_id()`, changes every stored ID.
CHUNK_NAMESPACE = uuid.UUID("041f766c-8608-465d-be3b-48fb9c502c69")

# The link opens the video this many seconds before the chunk starts.
LINK_LEAD_SECONDS = 3


@dataclass(frozen=True)
class ChunkSpeaker:
    label: str
    name: str | None
    role: str | None
    company: str | None
    share: float  # fraction of the chunk's words

    @property
    def display_name(self) -> str:
        """`Name (Company)`, `Name`, or the diarization label when unnamed."""
        if not self.name:
            return self.label
        return f"{self.name} ({self.company})" if self.company else self.name


@dataclass(frozen=True)
class Chunk:
    id: str
    from_id: str
    to_id: str
    unit_type: str
    title: str
    summary: str
    raw_tags: list[str]
    questions: list[str]
    start: float | None
    end: float | None
    url: str
    speakers: list[ChunkSpeaker]  # by share, highest first
    header: str
    text_display: str
    text_embed: str
    word_count: int
    prev_id: str | None = None
    next_id: str | None = None

    def to_dict(self) -> dict:
        data = asdict(self)
        # `from`/`to` as in the segmentation (`from` is a Python keyword)
        return {"id": data.pop("id"), "from": data.pop("from_id"), "to": data.pop("to_id"), **data}


def chunk_episode(numbered: NumberedTranscript, response: dict) -> list[Chunk]:
    """One chunk per non-filler unit, in transcript order, each linked to
    its non-filler neighbours (filler never reaches the index, so a link to
    it would dangle)."""
    position = {u.id: i for i, u in enumerate(numbered.units)}
    speakers = {s["label"]: s for s in response["speakers"]}
    fix = glossary_fixer(response["glossary"])
    times = id_times(numbered.units)

    chunks = []
    for unit in response["units"]:
        if unit["type"] == FILLER:
            continue
        ids = numbered.units[position[unit["from"]] : position[unit["to"]] + 1]
        chunks.append(_chunk(numbered, unit, ids, speakers, fix, times))

    return [
        replace(
            c,
            prev_id=chunks[i - 1].id if i > 0 else None,
            next_id=chunks[i + 1].id if i + 1 < len(chunks) else None,
        )
        for i, c in enumerate(chunks)
    ]


def _chunk(
    numbered: NumberedTranscript,
    unit: dict,
    ids: list[IdUnit],
    speakers: dict[str, dict],
    fix: Callable[[str], str],
    times: dict[str, tuple[float | None, float | None]],
) -> Chunk:
    # Runs of consecutive IDs from the same speaker, so a unit that starts
    # mid-monologue stays on one line.
    runs = [
        (label, " ".join(u.text for u in group))
        for label, group in groupby(ids, key=lambda u: u.speaker)
    ]
    chunk_speakers = speaker_shares(runs, speakers)
    names = {s.label: s.display_name for s in chunk_speakers}
    start, end = times[ids[0].id][0], times[ids[-1].id][1]
    return Chunk(
        id=chunk_id(numbered.video_id, unit["from"]),
        from_id=unit["from"],
        to_id=unit["to"],
        unit_type=unit["type"],
        title=unit["title"],
        summary=unit["summary"],
        raw_tags=unit["raw_tags"],
        questions=unit["questions"],
        start=start,
        end=end,
        url=video_link(numbered.meta, numbered.video_id, start),
        speakers=chunk_speakers,
        header=chunk_header(chunk_speakers, numbered.meta, unit["summary"]),
        text_display="\n".join(f"{names[label]}: {fix(text)}" for label, text in runs),
        text_embed="\n".join(fix(text) for _, text in runs),
        word_count=sum(len(text.split()) for _, text in runs),
    )


def chunk_id(video_id: str, from_id: str) -> str:
    """Deterministic: chunking the same segmentation again gives the same IDs."""
    return str(uuid.uuid5(CHUNK_NAMESPACE, f"{video_id}/{from_id}"))


def speaker_shares(runs: list[tuple[str, str]], speakers: dict[str, dict]) -> list[ChunkSpeaker]:
    """Each speaker's fraction of the words (original text, before the
    glossary), highest first; ties keep the order of appearance."""
    words: Counter[str] = Counter()
    for label, text in runs:
        words[label] += len(text.split())
    total = sum(words.values())
    result = []
    for label, count in sorted(words.items(), key=lambda item: -item[1]):
        info = speakers.get(label, {})
        result.append(
            ChunkSpeaker(
                label=label,
                name=info.get("name"),
                role=info.get("role"),
                company=info.get("company"),
                share=round(count / total, 2) if total else 0.0,
            )
        )
    return result


def glossary_fixer(glossary: list[dict]) -> Callable[[str], str]:
    """Replaces each `wrong` with its `right`: whole words only ("Autal"
    must not touch "Nautal"), ignoring case ("en autal"), longest entry
    first, in a single pass, so a replacement is never rewritten by another
    entry. Entries with an empty `wrong` or with `wrong == right` are
    ignored."""
    entries = sorted(
        (
            (g["wrong"].strip(), g["right"])
            for g in glossary
            if g["wrong"].strip() and g["wrong"] != g["right"]
        ),
        key=lambda entry: len(entry[0]),
        reverse=True,
    )
    if not entries:
        return lambda text: text
    # One named group per entry tells which one matched. `\w` is
    # Unicode-aware, so accented letters count as part of a word.
    alternatives = "|".join(f"(?P<g{i}>{re.escape(wrong)})" for i, (wrong, _) in enumerate(entries))
    pattern = re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)

    def fix(text: str) -> str:
        return pattern.sub(lambda m: entries[int(m.lastgroup[1:])][1], text)

    return fix


def id_times(units: list[IdUnit]) -> dict[str, tuple[float | None, float | None]]:
    """(start, end) of every ID. A whole turn keeps its own times. A sentence
    only knows its turn's times, so its start and end are interpolated by
    character offset within the turn."""
    times = {}
    for _, group in groupby(units, key=lambda u: u.turn):
        turn = list(group)
        start, end = turn[0].start, turn[0].end
        total = sum(len(u.text) for u in turn) + len(turn) - 1  # joined by spaces
        offset = 0
        for u in turn:
            after = offset + len(u.text)
            times[u.id] = (
                _interpolate(start, end, offset / total if total else 0.0),
                _interpolate(start, end, after / total if total else 1.0),
            )
            offset = after + 1
    return times


def _interpolate(start: float | None, end: float | None, ratio: float) -> float | None:
    if ratio == 0:
        return start
    if ratio == 1:
        return end
    if start is None or end is None:
        return None
    return round(start + (end - start) * ratio, 3)


def video_link(meta: VideoMeta, video_id: str, start: float | None) -> str:
    """The video URL, starting LINK_LEAD_SECONDS before `start`."""
    base = meta.webpage_url or f"https://www.youtube.com/watch?v={video_id}"
    if start is None:
        return base
    separator = "&" if "?" in base else "?"
    return f"{base}{separator}t={max(0, math.floor(start) - LINK_LEAD_SECONDS)}s"


def chunk_header(speakers: list[ChunkSpeaker], meta: VideoMeta, summary: str) -> str:
    """`Name (Company) · «Episode title» (year)`, then the unit summary.

    It names the guests, by share; with no named guest, the named speaker
    with the most words. No connector words, so it carries no fixed language
    into the Spanish text it is embedded with. Missing parts are left out."""
    named = [s for s in speakers if s.name]
    who = [s for s in named if s.role == GUEST] or named[:1]
    title = f"«{meta.title}»" if meta.title else ""
    year = f"({meta.published[:4]})" if meta.published else ""
    episode = " ".join(part for part in (title, year) if part)
    first = " · ".join(part for part in (", ".join(s.display_name for s in who), episode) if part)
    return "\n".join(part for part in (first, summary.strip()) if part)

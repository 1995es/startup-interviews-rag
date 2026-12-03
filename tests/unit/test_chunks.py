import pytest

from startup_interviews_rag.domain.chunks import (
    ChunkSpeaker,
    chunk_episode,
    chunk_header,
    glossary_fixer,
    id_times,
    video_link,
)
from startup_interviews_rag.domain.numbering import IdUnit, NumberedTranscript
from startup_interviews_rag.domain.video import VideoMeta

META = VideoMeta(
    id="vid",
    title="Alquiler de barcos con Octavi Uyà de Nautal - Podcast 121",
    published="2020-01-07",
    webpage_url="https://www.youtube.com/watch?v=vid",
)
SPEAKERS = [
    {"label": "SPEAKER_00", "name": None, "role": "otro", "company": None},
    {"label": "SPEAKER_01", "name": "Octavi Uyà", "role": "invitado", "company": "Nautal"},
    {"label": "SPEAKER_02", "name": "Bernat Farrero", "role": "anfitrión", "company": "Itnig"},
]


def turn(id_: str, speaker: str, text: str, start: float | None = 0.0, end=None) -> IdUnit:
    return IdUnit(id_, id_.split(".")[0], speaker, start, end if end is not None else start, text)


def make_numbered(
    *units: IdUnit, video_id: str = "vid", meta: VideoMeta = META
) -> NumberedTranscript:
    return NumberedTranscript(video_id=video_id, meta=meta, prompt="", units=list(units))


def unit(from_id: str, to_id: str, type_: str = "anecdota") -> dict:
    return {
        "from": from_id,
        "to": to_id,
        "type": type_,
        "title": f"Título {from_id}",
        "summary": f"Resumen {from_id}.",
        "raw_tags": ["primeros clientes"],
        "questions": ["¿Cómo empezó?"],
    }


def response(*units: dict, glossary: list[dict] | None = None) -> dict:
    return {
        "speakers": SPEAKERS,
        "units": list(units),
        "glossary": glossary or [],
        "episode_summary": "Resumen del episodio.",
    }


# Step 2.4: cutting, texts, glossary, speakers, IDs and links


def test_each_speaker_run_gets_its_own_labelled_line():
    numbered = make_numbered(
        turn("t001", "SPEAKER_01", "Puse mi propio velero."),
        turn("t002", "SPEAKER_02", "¿Y funcionó?"),
    )
    [chunk] = chunk_episode(numbered, response(unit("t001", "t002")))
    assert chunk.text_display == (
        "Octavi Uyà (Nautal): Puse mi propio velero.\nBernat Farrero (Itnig): ¿Y funcionó?"
    )
    assert chunk.text_embed == "Puse mi propio velero.\n¿Y funcionó?"
    assert (chunk.from_id, chunk.to_id, chunk.unit_type) == ("t001", "t002", "anecdota")
    assert chunk.title == "Título t001" and chunk.summary == "Resumen t001."
    assert chunk.raw_tags == ["primeros clientes"] and chunk.questions == ["¿Cómo empezó?"]
    assert chunk.word_count == 6


def test_a_unit_inside_a_split_turn_takes_exactly_its_sentences_on_one_line():
    numbered = make_numbered(
        turn("t001", "SPEAKER_02", "Cuéntanos."),
        *(turn(f"t002.s{k}", "SPEAKER_01", f"Frase {k}.") for k in range(1, 6)),
    )
    units = (unit("t001", "t002.s1"), unit("t002.s2", "t002.s4"), unit("t002.s5", "t002.s5"))
    chunk = chunk_episode(numbered, response(*units))[1]
    assert chunk.text_display == "Octavi Uyà (Nautal): Frase 2. Frase 3. Frase 4."
    assert chunk.text_embed == "Frase 2. Frase 3. Frase 4."


def test_filler_is_dropped_and_neighbours_skip_it():
    numbered = make_numbered(*(turn(f"t00{i}", "SPEAKER_01", f"Texto {i}.") for i in range(1, 4)))
    units = (unit("t001", "t001"), unit("t002", "t002", "relleno"), unit("t003", "t003", "consejo"))
    first, second = chunk_episode(numbered, response(*units))
    assert (first.from_id, second.from_id) == ("t001", "t003")
    assert first.prev_id is None and first.next_id == second.id
    assert second.prev_id == first.id and second.next_id is None


def test_only_filler_gives_no_chunks():
    numbered = make_numbered(
        turn("t001", "SPEAKER_00", "Hola."), turn("t002", "SPEAKER_01", "Hola.")
    )
    units = (unit("t001", "t001", "relleno"), unit("t002", "t002", "relleno"))
    assert chunk_episode(numbered, response(*units)) == []


def test_ids_are_deterministic_and_depend_on_the_video():
    units = (turn("t001", "SPEAKER_01", "Uno."), turn("t002", "SPEAKER_01", "Dos."))
    seg = response(unit("t001", "t001"), unit("t002", "t002"))
    ids = [c.id for c in chunk_episode(make_numbered(*units), seg)]
    assert ids == [c.id for c in chunk_episode(make_numbered(*units), seg)]
    assert len(set(ids)) == 2
    other = chunk_episode(make_numbered(*units, video_id="other"), seg)
    assert other[0].id != ids[0]


def test_glossary_fixes_whole_words_in_any_case_and_leaves_correct_words_alone():
    fix = glossary_fixer([{"wrong": "Autal", "right": "Nautal"}])
    assert fix("lo puse en Autal y en autal, ya en Nautal") == (
        "lo puse en Nautal y en Nautal, ya en Nautal"
    )


def test_glossary_does_not_touch_a_longer_word():
    fix = glossary_fixer([{"wrong": "foros del IES", "right": "foros del IESE"}])
    assert fix("en los foros del IESE y en los foros del IES.") == (
        "en los foros del IESE y en los foros del IESE."
    )


def test_glossary_runs_in_a_single_pass():
    fix = glossary_fixer(
        [{"wrong": "Autal", "right": "Nautal"}, {"wrong": "Nautal", "right": "Otra"}]
    )
    assert fix("en Autal") == "en Nautal"


def test_glossary_prefers_the_longest_entry():
    fix = glossary_fixer(
        [{"wrong": "Sea", "right": "Mar"}, {"wrong": "Sea Rocket", "right": "Seedrocket"}]
    )
    assert fix("con Sea Rocket") == "con Seedrocket"


@pytest.mark.parametrize(
    "entry", [{"wrong": "", "right": "x"}, {"wrong": "Itnig", "right": "Itnig"}]
)
def test_empty_or_identity_glossary_entries_change_nothing(entry):
    assert glossary_fixer([entry])("en Itnig, con x") == "en Itnig, con x"


def test_glossary_applies_to_both_texts():
    numbered = make_numbered(turn("t001", "SPEAKER_01", "Monté Autal."))
    glossary = [{"wrong": "Autal", "right": "Nautal"}]
    [chunk] = chunk_episode(numbered, response(unit("t001", "t001"), glossary=glossary))
    assert chunk.text_display == "Octavi Uyà (Nautal): Monté Nautal."
    assert chunk.text_embed == "Monté Nautal."


def test_a_speaker_without_name_is_labelled_by_diarization_label():
    numbered = make_numbered(turn("t001", "SPEAKER_00", "Patrocina este episodio."))
    [chunk] = chunk_episode(numbered, response(unit("t001", "t001")))
    assert chunk.text_display == "SPEAKER_00: Patrocina este episodio."


def test_speaker_shares_are_word_fractions_highest_first():
    numbered = make_numbered(
        turn("t001", "SPEAKER_02", " ".join(["pregunta"] * 10)),
        turn("t002", "SPEAKER_01", " ".join(["respuesta"] * 30)),
    )
    [chunk] = chunk_episode(numbered, response(unit("t001", "t002")))
    assert chunk.speakers == [
        ChunkSpeaker("SPEAKER_01", "Octavi Uyà", "invitado", "Nautal", 0.75),
        ChunkSpeaker("SPEAKER_02", "Bernat Farrero", "anfitrión", "Itnig", 0.25),
    ]


def test_to_dict_uses_the_segmentation_field_names():
    numbered = make_numbered(turn("t001", "SPEAKER_01", "Uno."))
    [chunk] = chunk_episode(numbered, response(unit("t001", "t001")))
    data = chunk.to_dict()
    assert list(data)[:3] == ["id", "from", "to"]
    assert data["speakers"][0]["share"] == 1.0


# Step 2.5: timestamps and links


def test_whole_turns_keep_their_own_times():
    numbered = make_numbered(
        *(turn(f"t00{i}", "SPEAKER_01", f"Texto {i}.", 10.0 * i, 10.0 * i + 8) for i in (3, 4, 5))
    )
    [chunk] = chunk_episode(numbered, response(unit("t003", "t005")))
    assert (chunk.start, chunk.end) == (30.0, 58.0)


def test_sentence_times_are_interpolated_by_character_offset():
    s1, s2 = "a" * 29 + ".", "b" * 69 + "."  # 30 and 70 characters
    units = [turn("t001.s1", "SPEAKER_01", s1, 100.0, 110.0)]
    units.append(turn("t001.s2", "SPEAKER_01", s2, 100.0, 110.0))
    times = id_times(units)
    assert times["t001.s1"][0] == 100.0 and times["t001.s2"][1] == 110.0
    assert times["t001.s1"][1] == pytest.approx(103.0, abs=0.5)
    assert times["t001.s2"][0] == pytest.approx(103.0, abs=0.5)


def test_a_turn_without_duration_gives_its_sentences_the_same_time():
    units = [turn(f"t001.s{k}", "SPEAKER_01", "Frase.", 50.0, 50.0) for k in (1, 2, 3)]
    assert set(id_times(units).values()) == {(50.0, 50.0)}


def test_a_turn_without_times_gives_none():
    numbered = make_numbered(turn("t001", "SPEAKER_01", "Uno.", None))
    [chunk] = chunk_episode(numbered, response(unit("t001", "t001")))
    assert chunk.start is None and chunk.end is None
    assert chunk.url == "https://www.youtube.com/watch?v=vid"


def test_link_starts_three_seconds_early_and_never_below_zero():
    meta = VideoMeta(id="yOLw6ncCJwY", webpage_url="https://www.youtube.com/watch?v=yOLw6ncCJwY")
    assert video_link(meta, "yOLw6ncCJwY", 453.8).endswith("?v=yOLw6ncCJwY&t=450s")
    assert video_link(meta, "yOLw6ncCJwY", 1.2).endswith("&t=0s")


def test_link_falls_back_to_the_video_id():
    assert video_link(VideoMeta(id="vid"), "vid", 60.0) == (
        "https://www.youtube.com/watch?v=vid&t=57s"
    )


# Step 2.6: contextual header

GUEST = ChunkSpeaker("SPEAKER_01", "Octavi Uyà", "invitado", "Nautal", 0.86)
HOST = ChunkSpeaker("SPEAKER_02", "Bernat Farrero", "anfitrión", "Itnig", 0.14)


def test_header_names_the_guest_the_episode_and_its_year():
    assert chunk_header([GUEST, HOST], META, "Puso su velero.") == (
        "Octavi Uyà (Nautal) · «Alquiler de barcos con Octavi Uyà de Nautal - Podcast 121» "
        "(2020)\nPuso su velero."
    )


def test_header_falls_back_to_the_named_speaker_with_most_words():
    host = ChunkSpeaker("SPEAKER_02", "Bernat Farrero", "anfitrión", "Itnig", 1.0)
    assert chunk_header([host], META, "x").startswith("Bernat Farrero (Itnig) · «")


def test_header_without_named_speakers_starts_with_the_episode():
    nobody = ChunkSpeaker("SPEAKER_00", None, "otro", None, 1.0)
    assert chunk_header([nobody], META, "x").startswith("«Alquiler de barcos")


def test_header_without_a_date_has_no_year():
    meta = VideoMeta(id="vid", title="Episodio")
    assert chunk_header([GUEST], meta, "x") == "Octavi Uyà (Nautal) · «Episodio»\nx"

# Stage 2: ingestion with an LLM

How a transcript becomes chunks ready to index. An LLM reads the full episode once and
returns where to cut it, who each speaker is, and metadata for each unit: type, summary, 
free topic tags and the questions it answers. The chunks are then cut from the original 
transcript, so the LLM never changes what was said.

This is stage 2 of the pipeline described in the [README](../README.md). Stage 1,
[transcription](transcription.md), has already written the transcript
(`transcripts/{id}.json`) and the video metadata (`meta/{id}.json`). `ingest.py` runs steps 2.1 to 2.6 below and writes
`chunks/{id}.json`, which stage 3, [indexing](indexing.md), embeds.

**About the language.** The podcast, the transcripts and the people who will search
them are Spanish-speaking, so the data the LLM produces (titles, summaries, tags,
questions) is in Spanish. Spanish values below come with an English gloss.

```mermaid
flowchart TD
    A["transcripts/{id}.json<br/>meta/{id}.json"] --> C["2.1 Number turns and sentences"]
    C --> D{"cached in<br/>segments/{id}.json?"}
    D -->|no| E["2.2 One LLM call<br/>JSON schema output"]
    D -->|yes| F
    E --> F["2.3 Validate<br/>one retry with the errors"]
    F -->|fails twice| FB["no chunks"]
    F -->|ok| G["2.4 Cut the chunks<br/>2.5 Timestamps<br/>2.6 Contextual header"]
    G --> CH[("chunks/{id}.json")]
```

## Why an LLM

The stage 1 transcript already has the words, who says them and when, so the obvious
design is to cut it directly: one chunk per turn, per question and answer, or per
fixed-size window. None of those follows the meaning of a conversation, and a chunk is
only useful if it makes sense when it is retrieved on its own.

**A conversation's meaning spans turns.** An answer lacks context by itself: "yes, that
was the first one" says nothing without the question before it. An interjection can
make no sense unless it is read with the turn it reacts to. One story often runs across
several turns, broken up by the host's follow-ups, and one long turn can move through
several topics. A turn is a change of speaker, not a change of subject, so cutting by
turns either splits what belongs together or keeps together what does not, and a
fixed-size window cuts wherever the count runs out.

**Rules on turns depend on diarization.** Cutting at every question from the host only
works when every question is attributed to the host and asked with a question mark. A
question attributed to the guest, or a prompt phrased as a statement, leaves no cut. The
LLM reads what is said, so it cuts where the topic changes, at any turn or sentence,
whoever diarization says is speaking.

**The transcript lacks what retrieval and answering need.**

- Speakers are only labels (`SPEAKER_00`). Who they are, their role and their company
  come from the introductions, the title and the description.
- Names of people and companies can come out mistranscribed, which breaks exact-term
  search.
- Greetings, ads and intros would be indexed next to the content.
- Nothing says what a passage is about. Users ask in general terms ("how do I find my
  first customers?") and founders answer with their own story. A summary and the
  questions each unit answers close that gap at search time, and the contextual header
  (step 2.6) tells the embedding who is speaking and about what.

**What the LLM is not trusted with.** It returns IDs, never text, and the chunks are cut
from the original transcript (step 2.4). Apart from the glossary's name fixes, a mistake
by the LLM can misplace a cut or mislabel a unit, but it cannot change what a founder
said. Its cuts are checked before use (step 2.3).

**The cost.** One call per episode, cached in `segments/`, so changing how chunks are
cut does not call the LLM again. The rule-based alternative,
[deterministic ingestion](deterministic-ingestion.md), would be free, reproducible and
easier to debug, but it runs into the problems above. It was designed and not built.

## 2.1 Number the transcript

Each turn gets an ID with its start time and speaker label:

```
[t020 00:07:15 SPEAKER_01] Sí, sí, claro. Como digo, está fragmentado...
```

Turns over 150 words (`--max-turn-words`) are split into sentences with their own IDs,
`t021.s1`, `t021.s2`…, using a regex on `.`, `?` and `!`. The video's title, date and
description go above the transcript, because the transcript does not store them.

The LLM can only cut where there is an ID, and long turns are where the content is: in
the sample, 10 % of the turns are over 150 words but hold 46 % of the words. Without
sentence IDs, a monologue that covers several topics would become one chunk with one
vector, which matches none of its topics well. A question that diarization put inside
the guest's turn could not be separated either. When the regex splits in the wrong
place ("S.A.", "3.5"), the LLM gets one more cut point it does not have to use.

`ingest.py` rebuilds the numbering on every run (it takes milliseconds) and saves it
to `numbered_transcripts/{id}.txt`, the prompt as sent, and
`numbered_transcripts/{id}.json`, every ID with its original text. Both files are for
inspection; step 2.4 cuts from the numbering in memory. A numbered episode takes 12,000 to 22,000 input tokens, so it fits in one
call.

## 2.2 Ask the LLM where to cut

One call per episode, with the response forced to a JSON schema. It returns:

- `speakers`: `SPEAKER_XX → {name, role, company}`, inferred from the introductions,
  the title and the description.
- `units`: `{from, to}` ID ranges that cover the whole episode in order, without gaps
  or overlaps. Each unit tells one thing (an anecdote, a piece of advice, an
  explanation) and makes sense on its own. Each unit has:
  - `type`: `anecdota | consejo | opinion | dato | relleno` (anecdote, advice,
    opinion, fact, filler).
  - `title` and a 1–2 sentence `summary` that names people and companies.
  - `raw_tags`: 0 to 4 free tags naming the business problem, such as
    `primeros clientes` (first customers) or `financiación` (fundraising). They must be
    generic: never a sector, product, company or person from the episode (`barcos`,
    *boats*, is wrong for Nautal). Filler gets none. They are mapped to canonical tags
    later, in [indexing](indexing.md).
  - `questions`: 2 to 4 questions the unit answers, phrased the way a user would ask
    them.
- `glossary`: fixes for mistranscribed names (`Autal → Nautal`,
  `Citrocket → Seedrocket`).
- `episode_summary`: 3 to 5 sentences.

The prompt and the schema are in `domain/segmentation.py`. The provider is Anthropic
(default) or OpenRouter, chosen with `LLM_PROVIDER` or `--provider`.

The response is cached in `segments/{id}.json`, keyed by model, `PROMPT_VERSION` and
`--max-turn-words`. A rerun with the same key does not call the LLM; `--force` does.
Changing the prompt without bumping `PROMPT_VERSION` keeps the old responses.

## 2.3 Validate the response

`domain/validation.py` checks what a schema cannot:

- every `from` and `to` is an existing ID, and `from` does not come after `to`;
- units follow the transcript order and every ID belongs to exactly one unit;
- every unit has 80 to 600 words, except `relleno` (filler);
- every `SPEAKER_XX` in the transcript appears in `speakers`.

If a check fails, `ingest.py` calls the LLM once more with the errors appended. Each
error names the unit and the IDs (`not covered by any unit: t020-t025`), so the LLM
knows what to fix. If the retry fails too, the record is stored with its
`validation_errors`, the episode gets no chunks and `ingest.py` lists it at the end of
the run.

Cached responses are validated on every run too. A first attempt that failed gets its
retry on the next run; a failed retry is final until `--force`.

## 2.4 Cut the chunks

The chunks are rebuilt on every run and make no LLM calls, so changing how they are
cut only takes running `ingest.py` again: the segmentation comes from the cache. An
episode whose segmentation does not validate loses any `chunks/{id}.json` it had, so
indexing never reads stale chunks. The same goes for an episode whose segmenting fails
with an error (the LLM call or its retry, a missing file): its old chunks may have been
cut from an earlier transcript, and the next successful run rebuilds them.

Each unit, except filler, becomes one chunk in the format of the
[chunk contract](indexing.md#the-chunk-contract). This step makes the fields as
follows:

- `text_display` has one line for each run of the same speaker. The label of a line is
  `Name (Company): …`, `Name: …` or, if the speaker has no name, `SPEAKER_00: …`.
- `text_embed` has the same lines, without the labels.
- The glossary corrects the two texts. It replaces whole words only and ignores case,
  so "Autal" does not change "Nautal".
- `prev_id` and `next_id` skip the filler units.
- `id` is `uuid5(CHUNK_NAMESPACE, "<video_id>/<from_id>")`. Do not change the namespace
  in `domain/chunks.py`: every chunk `id` is also a Qdrant point ID.

## 2.5 Compute the timestamps

`start` and `end` come from the first and last ID. A sentence ID only knows its turn's
times, so its own times are interpolated by character position within the turn
(±10–20 s). The link opens the video 3 s before `start`:
`<webpage_url>&t=<max(0, floor(start) − 3)>s`, or no `t` when the time is unknown.

## 2.6 Add the contextual header

The header tells the embedding who is speaking and what the chunk is about, even when
the text alone says only "yes, it was the first one":

```
Octavi Uyà (Nautal) · «Alquiler de barcos con Octavi Uyà de Nautal - Podcast 121» (2020)
Para arrancar la oferta del marketplace, Octavi puso su propio velero en Nautal.
```

(*"Octavi Uyà (Nautal) · 'Boat rental with Octavi Uyà from Nautal - Podcast 121'
(2020). To kick-start the marketplace's supply, Octavi listed his own sailboat on
Nautal."*)

The first line names the chunk's guests (role `invitado`, *guest*) or, with none, the
named speaker with the most words, then the episode title and year. The second line is
the unit's summary. It has no connector words, so it adds no fixed language to the
Spanish text.

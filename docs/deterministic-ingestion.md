# Deterministic ingestion (no LLM)

> **Status: design only, not implemented.** A rule-based way to run stage 2 of the
> pipeline without an LLM. It was the baseline the [LLM ingestion](llm-ingestion.md)
> was compared against, and nothing in the pipeline uses it.

Turns each transcript (`transcripts/<id>.json`) into question → answer chunks using only
Python rules: who is speaking, where there is a question and how many words the chunk
holds. It is free, bit-for-bit reproducible and debuggable, but it depends entirely on
diarization. When diarization fails, it produces micro-chunks on follow-up questions or
blocks several minutes long with no cut (Wallbox, 07:54–15:53: 1,404 words in a single
chunk).

The output is `chunks/{id}.json`, in the same format the LLM ingestion writes
([the chunk contract](indexing.md#the-chunk-contract)), so [indexing](indexing.md)
treats both alike.

## Diagram

```mermaid
flowchart TD
    A["transcript (transcribe.py)<br/>transcripts/{id}.json<br/>[{text, speaker, start, end}]"] --> C
    B["yt-dlp --dump-json<br/>meta/{id}.json<br/>title, description, date"] --> C

    C["Classify episode<br/>interview / roundtable / other"] -->|roundtable| X["Exclude, or sliding<br/>window of turns (fallback)"]
    C -->|interview| D["Speaker roles<br/>guest / host / other"]
    D --> E["Remove noise<br/>ads, producer intro, cold open"]
    E --> F["Question → answer cuts"]
    F --> G["Normalize sizes<br/>merge under 120 · split over 500"]
    G --> H["Timestamps<br/>turn start + interpolation"]
    H --> I["Normalize entities<br/>glossary: Autal → Nautal"]
    I --> J["Template header"]
    J --> CH[("chunks/{id}.json")]
    CH --> IX["Indexing<br/>(indexing.md)"]
```

## Steps

### Classify the episode

- **Input:** turns and metadata. The transcript does not store the title or the
  description, so they are fetched separately with `yt-dlp --dump-json <url>`
  (`meta/{id}.json`), as in `samples/selection.json`.
- **Rules, in this order:**
  1. The title contains `Tertulia` (roundtable) → `tertulia`.
  2. The main speaker holds more than 70 % of the words → `entrevista` (interview).
  3. Anything else → `otro` (other).
- **Output:** `episode_type`. Roundtables have no question → answer structure: they are
  excluded or processed with a ~300-word window of turns with a one-turn overlap.

### Assign speaker roles

- **Guest:** the speaker with the most words.
- **Host:** the speaker with the second most words.
- **Other:** any speaker with less than 2 % of the words (voice-over, ads, diarization
  errors).
- **Names, only if a regex finds them:**
  - Guest and company, in titles like `con <Name> de <Company>` (*with <Name> from
    <Company>*).
  - Host, in self-introductions like `Yo soy <Name> <Surname>` (*I am …*) in the first
    2 minutes, checked against a fixed list of known hosts (Bernat Farrero…).
  - With no match, `name: null`.
- **Limit:** without an LLM, name resolution is partial. In interviews with several
  guests or unusual titles it stays empty.

### Remove the noise

These turns do not go into any chunk:

- **Ads:** turns in the first 2 minutes containing `patrocina` (*sponsors*),
  `Descubre más en` (*find out more at*) or a domain (`\w+\.com`).
- **Producer intro:** opening turns by a speaker with role `other`. In Wallbox it runs
  from 0 to 148 s and summarizes the episode, so it would duplicate search results.
- **Cold open:** turns in the first 90 s whose text reappears later (Jaccard similarity
  over 5-word shingles > 0.6). The later occurrence, which has context, is kept.

### Cut by question → answer

- A new chunk starts when three conditions hold:
  - someone other than the guest is speaking,
  - the turn contains `?` and has 6 words or more,
  - the current chunk already contains a guest turn.
- The host's short interjections (`¿Ah, sí?`, `Pitch complicado, ¿eh?`) stay inside
  the current chunk.
- **Limit:** questions that diarization put inside the guest's turn do not trigger a
  cut (Nautal, 07:15: "¿Y cómo es la evolución?"). Neither do prompts without a question
  mark ("Para explicarlo para tontos, vosotros hacéis el enchufe" — *"to put it simply,
  you make the plug"*).

### Normalize sizes

- **Merge:** a chunk under 120 words is merged into the previous one if both belong to
  the same guest answer. This fixes chained follow-up questions. In Nautal, from 01:54
  to 03:21, four chunks of 33 to 112 words came out for a single story.
- **Split:** a chunk over 500 words is split by sentences into ~300-word pieces with a
  1–2 sentence overlap. The original question is repeated as a header on each piece.
- **Limit:** the cut is by size, not by topic. A monologue that changes topic halfway
  gets split at an arbitrary point.

### Compute the timestamps

- The chunk's `start` and `end` are those of its first and last turns.
- For pieces that start inside a turn, the time is linearly interpolated by character
  position: `turn_start + (offset / len(text)) × duration`. The measured pace is ~2.8
  words/s and the typical error ±10–20 s.
- The link is built as `https://www.youtube.com/watch?v=<id>&t=<start − 3>s`, so it does
  not start mid-sentence.

### Normalize entities

- The glossary has two sources:
  - Fixed: `ITNIC`, `Indy`, `Itnic` → `Itnig`.
  - Per episode: person and company names from the title and the description, matched
    with variants in the text by edit distance (`Autal` → `Nautal`,
    `Octavio Ullá` → `Octavi Uyà`).
- It is applied to `text_embed`. `text_display` keeps the original transcript.

### Add the template header

A header built from metadata only is prepended to the text that gets embedded:

```
{title} ({year}). {guest name or "Invitado"}, {company}.
Pregunta: {the host's first question in the chunk}
```

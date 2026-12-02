# Stage 3: indexing

> **Status: design only, not implemented.** `docker-compose.yml` already runs Qdrant
> locally.

How chunks become searchable. The input is `chunks/{id}.json`.

## Diagram

```mermaid
flowchart TD
    I["Stage 2: ingestion"] --> CH
    CH[("chunks/{id}.json")] --> E["3.1 BGE-M3 embeddings<br/>dense_text · dense_summary<br/>questions · sparse"]
    E --> Q[("3.2 Qdrant<br/>itnig_chunks")]
    CH -.->|raw_tags| N["3.3 Future: normalize tags<br/>raw_tags → tag_map.yaml"]
    N -.->|canonical tags| Q
```

## The chunk contract

`chunks/{id}.json` is the boundary between ingestion and indexing. It has this shape:

- `video_id`.
- `segmentation`: provenance of the cuts, `provider`, `model` and `prompt_version`.
- `episode`: `title`, `published`, `url` and `episode_summary`.
- `chunks`, in transcript order, each with:
  - `id`: a stable UUID, used as the Qdrant point ID. Re-running the ingestion must
    produce the same IDs, so loading again overwrites instead of duplicating.
  - `from`, `to`: the first and last transcript ID of the chunk.
  - Unit metadata: `unit_type`, `title`, `summary`, `raw_tags`, `questions`. They can
    be empty.
  - `start`, `end` (seconds, `null` when unknown) and `url` (the video at `start`, 3 s
    early).
  - `speakers`: who talks in the chunk (`label`, `name`, `role`, `company`) and their
    `share` of its words, highest first.
  - `header`: who is speaking and what the episode and the chunk are about. It is kept
    apart from the text and prepended to it at embedding time.
  - `text_display`, with a name on each line (what the answering LLM reads), and
    `text_embed`, the same text without labels (what gets embedded).
  - `word_count`.
  - `prev_id`, `next_id`: the neighbouring chunks, `null` at either end. They let the
    answer step add the context of a retrieved chunk.

Filler (greetings, jokes, ads) never becomes a chunk, so everything in the file is
meant to be indexed.

## Steps

### 3.1 Compute the embeddings (several representations per chunk)

BGE-M3 computes all of them locally. It accepts up to 8,192 tokens (a 500-word chunk is
about 700) and produces dense and sparse vectors in a single pass.

| Vector (Qdrant) | What is embedded | What for |
|---|---|---|
| `dense_text` | `header` + `text_embed` | Matching the literal content |
| `dense_summary` | `summary` | Abstract queries ("first customers") vs. concrete text ("I listed my sailboat") |
| `questions` | each of the `questions` (multi-vector, `max_sim` comparator) | Question ↔ question similarity with the user's query |
| `sparse` | `header` + `text_embed` | Exact terms: company names, "tablón de anuncios", "freemium" |

Each episode also gets a point of its own with `type: "episode"` and
`episode_summary`, for broad queries and to diversify results across episodes.

### 3.2 Load into Qdrant

- **Collection:** `itnig_chunks`, with named vectors (`dense_text`, `dense_summary`,
  `questions` multi-vector and `sparse`).
- **Point ID:** the chunk `id`, as is.
- **Payload:** the chunk fields, except `id`, `from`, `to` and `word_count`, plus three
  fields of the file: `video_id`, `episode` (without `episode_summary`) and
  `segmentation`.

```json
{
  "video_id": "yOLw6ncCJwY",
  "episode": {
    "title": "Alquiler de barcos con Octavi Uyà de Nautal - Podcast 121",
    "published": "2020-01-07",
    "url": "https://www.youtube.com/watch?v=yOLw6ncCJwY"
  },
  "segmentation": {"provider": "anthropic", "model": "claude-opus-5-5", "prompt_version": "seg-2"},
  "start": 453.8,
  "end": 525.9,
  "url": "https://www.youtube.com/watch?v=yOLw6ncCJwY&t=450s",
  "speakers": [
    {"label": "SPEAKER_01", "name": "Octavi Uyà", "role": "invitado", "company": "Nautal", "share": 0.86},
    {"label": "SPEAKER_02", "name": "Bernat Farrero", "role": "anfitrión", "company": "Itnig", "share": 0.14}
  ],
  "unit_type": "anecdota",
  "title": "El primer barco de la plataforma fue el suyo",
  "summary": "Para arrancar la oferta del marketplace, Octavi puso su propio velero en Nautal.",
  "raw_tags": ["primeros clientes", "marketplace"],
  "questions": ["¿Cómo consiguió Nautal sus primeros barcos?", "¿Cómo arrancar la oferta de un marketplace?"],
  "header": "Octavi Uyà (Nautal) · «Alquiler de barcos con Octavi Uyà de Nautal - Podcast 121» (2020)\nPara arrancar la oferta del marketplace, Octavi puso su propio velero en Nautal.",
  "text_display": "Bernat Farrero (Itnig): ¿Y cómo es la evolución? ...\nOctavi Uyà (Nautal): Sí, sí, fue el primero...",
  "text_embed": "...",
  "prev_id": "…",
  "next_id": "…"
}
```

### 3.3 Future: normalize the tags

`raw_tags` are free text, made for each episode on its own, so the same idea comes out
under different names depending on the episode (`primeros clientes`, `captación de los
primeros usuarios`…) and at uneven granularity (`financiación` vs. `ronda seed con
business angels`). For vector search this does not matter, because it searches by
meaning. For filtering it does: with five synonyms, the `primeros clientes` filter
misses the other four.

**Not needed for the first question → answer system.** It gets done when a concrete
feature asks for it:

- **Facets in the web app:** "Explore → First customers (43 experiences from 31
  founders)".
- **Corpus analysis:** what gets talked about, which topics have few experiences and
  which videos to ingest next.
- **Evaluation:** stratify the golden set by topic and measure recall per tag.

Doing it once the full corpus is ingested gives a map based on all the data, not on a
sample.

**Process:**

1. `normalize_tags.py` collects every `raw_tag` in `chunks/*.json` with its
   frequency.
2. An LLM groups them, in a single call, into 20–30 canonical tags. For each one it
   gives the name, a one-line definition, what it excludes and the list of `raw_tags`
   it absorbs.
3. The result is written to `tag_map.yaml`, and a person reviews it.
4. At load time (step 3.2), `tags = [tag_map[t] for t in raw_tags]`, without an LLM.
   `raw_tags` stay in the payload, so the original, more specific wording is still
   available.

**Design rules for the map:**

- **A single axis: the topic.** Sector, company and unit type are separate payload
  fields.
- **Granularity:** each canonical tag should cover between 2 % and 15 % of the units.
  Below that it is merged with another; above it, it is split.
- **A flat list**, or two levels at most.
- **Signal of a missing topic:** more than 10 % of the units having `raw_tags` with no
  match in the map.

Changing the taxonomy means editing `tag_map.yaml` and reloading Qdrant. The ingestion
does not run again.

## Open decisions

To decide when this stage is built:

- **Vectors of a chunk without unit metadata.** A chunk with no `summary` and no
  `questions` cannot have `dense_summary` or `questions` vectors. Decide if such a chunk
  has only `dense_text` and `sparse` in the same collection, or if it goes to a
  different collection.
- **Old points of an episode.** A chunk `id` is stable only while the cuts of the
  episode do not change. If the ingestion cuts an episode differently, the new chunks
  get new IDs, and the points of the old chunks stay in Qdrant. A possible solution:
  delete all points of the episode by `video_id` before the episode is loaded again.

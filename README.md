# startup-interviews-rag

A retrieval-augmented generation (RAG) system over the interviews of
[Itnig](https://www.youtube.com/@itnig), a Spanish podcast about startups and
entrepreneurship. Ask *"how do I find my first customers?"* or *"how do I validate an
idea?"* and get back what the founders who were interviewed actually did, with a link
to the exact minute of the video where they tell it.

> **Status: work in progress.** Ingestion and indexing work, from a YouTube URL to
> chunks that are searchable in Qdrant. Retrieval, answers and the web frontend are not
> built yet.

## How it works

1. **Transcribe** (`transcribe.py`). Downloads the episode's audio from YouTube,
   transcribes it and works out who speaks when. The result is the conversation as a
   list of speaker turns with their timings, in `transcripts/<id>.json`. More details
   in [`docs/transcription.md`](docs/transcription.md).
2. **Ingest** (`ingest.py`). An LLM reads the whole episode and splits it into
   self-contained units (an anecdote, a piece of advice, an opinion), drops the small
   talk, works out who each speaker is and fixes names the transcription got wrong.
   Each unit gets a summary, topic tags and the questions it answers. Apart from those
   names, its text is the founder's own words from the transcript: the LLM does not
   paraphrase it. Each chunk links to the minute of the video where it starts and has
   a header with who is speaking and what about. The result is `chunks/<id>.json`.
   More details in [`docs/llm-ingestion.md`](docs/llm-ingestion.md).
3. **Index** (`index.py`). BGE-M3 computes the vectors of each chunk on the local
   machine: one dense vector and one sparse vector of its header and text, and one
   dense vector for each of its questions. The chunks become points in a local Qdrant
   collection, searchable by meaning and by exact terms such as company names. A rerun
   replaces the points of the episode. More details in
   [`docs/indexing.md`](docs/indexing.md).
4. **Answer questions**. Retrieval, answer generation, an API and a web frontend.

## Getting started

Requirements: Python 3.11–3.12, [Poetry](https://python-poetry.org/) 2.x and `ffmpeg`
on the PATH (`brew install ffmpeg` / `apt install ffmpeg` / `winget install Gyan.FFmpeg`).
An NVIDIA GPU is recommended; without one the pipeline falls back to CPU/int8, which is
much slower.

```bash
poetry install
cp .env.template .env   # fill in the keys you need
docker compose up -d    # Qdrant on localhost:6333, for stage 3
```

`.env` holds:

```bash
HF_TOKEN=hf_...                  # optional: speaker diarization
LLM_PROVIDER=anthropic           # anthropic (default) | openrouter
LLM_MODEL=                       # optional: defaults to the provider's model
ANTHROPIC_API_KEY=sk-ant-...     # only the chosen provider's key is required
OPENROUTER_API_KEY=sk-or-...
QDRANT_URL=                      # optional: defaults to http://localhost:6333
```

Diarization needs a [Hugging Face](https://huggingface.co/) token and the terms of
[`pyannote/speaker-diarization-3.1`](https://huggingface.co/pyannote/speaker-diarization-3.1)
accepted with the same account. Without it, the audio is still transcribed but every
turn comes out as `SPEAKER_00`. No GPU? The
[Colab notebook](notebooks/h1_diarization_check.ipynb) runs transcription and
diarization on a free T4.

Each stage that exists has one script, run by path:

```bash
# Stage 1. URL -> meta/<id>.json, audio/<id>.wav, transcripts/<id>.json
poetry run python startup_interviews_rag/interfaces/cli/transcribe.py "https://www.youtube.com/watch?v=yOLw6ncCJwY" --language es --min-speakers 2

# Stage 2. transcripts/<id>.json -> chunks/<id>.json (without an id: every transcript)
poetry run python startup_interviews_rag/interfaces/cli/ingest.py yOLw6ncCJwY [--provider openrouter] [--model ...] [--force]

# Stage 3. chunks/<id>.json -> points in Qdrant (without an id: every chunks file)
poetry run python startup_interviews_rag/interfaces/cli/index.py yOLw6ncCJwY

# Not part of the pipeline: a transcript as readable Markdown, for reviewing it by eye
poetry run python startup_interviews_rag/utils/human_transcripts.py transcripts/yOLw6ncCJwY.json --timestamps

# Not part of the pipeline: a check query on Qdrant, to see that the load works
# ("How do I get my first customers?")
poetry run python startup_interviews_rag/utils/search_index.py "¿Cómo consigo mis primeros clientes?"
```

The first two scripts reuse what they already wrote: a stored transcript skips WhisperX
and a stored segmentation skips the LLM. `--force` redoes them. The chunks are rebuilt
on every run. `index.py` computes the vectors again on every run. Its first run
downloads the BGE-M3 model (about 2.3 GB) to the Hugging Face cache.

## Design notes

**Speaker turns are cut per word, not per segment.** A Whisper segment lasts about
20 s and often holds both a question and its answer, so grouping by segment speaker
destroys the dialogue.
[`domain/turns.py`](startup_interviews_rag/domain/turns.py) rebuilds turns from each word's speaker
and applies two fixes: `smooth_runs` absorbs runs shorter than `--min-words` (diarization
flips speaker on isolated words) and `snap_to_sentences` moves each boundary to the
nearest sentence end within ±3 words.

## Pinned versions

These pins were verified on Windows 11 with an RTX 4070; check with a real model load
before upgrading them:

- **`torch 2.8.0+cu126`** on Windows (2.13 fails to import there). The `+cu126` suffix
  matters: plain `2.8.0` lets the installer pick the CPU wheel. macOS and Linux get
  `2.8.0` from PyPI.
- **`ctranslate2 4.5.0`**: 4.8.1, the one `faster-whisper` pulls in, segfaults when
  loading any model.
- **`nvidia-cublas-cu12` / `nvidia-cudnn-cu12`** on Windows: CTranslate2 needs those
  DLLs, registered at import time before WhisperX loads.
- **`yt-dlp`** has to be kept up to date: an outdated one gets HTTP 403 from YouTube on
  every full download.

## License

The code is released under the [MIT License](LICENSE). The transcripts in
`samples/` are not covered by it: they come from Itnig's public videos and are
included for analysis and search purposes only; all rights to the original content
belong to Itnig.

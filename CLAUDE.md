# CLAUDE.md

## Description

A RAG system over the interviews of the Itnig startup podcast (Spanish). A user asks
"how do I find my first customers?" and gets the founders' experiences, with a link to
the minute in the video. The repository is public: code and docs must read well to an
outside reviewer.

The pipeline has four stages: 1 Transcribe (`transcribe.py`), 2 Ingest (`ingest.py`),
3 Index (`index.py`), 4 Answer. Stages 1 to 3 are done. Stage 4 (retrieval and
answers) is next.

The code is the package `startup_interviews_rag/`, with a hexagonal (ports and
adapters) architecture:

```
startup_interviews_rag/
├── domain/          pure logic: no I/O, no third-party dependencies
├── application/
│   ├── ports/       abstract classes the use cases need
│   └── use_cases/   TranscribeVideo, IngestEpisode, BuildChunks, IndexEpisode, ...
├── infrastructure/  driven adapters: WhisperX, yt-dlp, Anthropic, OpenRouter, JSON,
│                    BGE-M3 (FlagEmbedding), Qdrant
├── interfaces/cli/  driving adapters: transcribe.py, ingest.py, index.py (api/ later)
├── utils/           tools outside the pipeline: human_transcripts.py, search_index.py
├── config.py        Settings: environment + .env
├── container.py     composition root: the only place that picks adapters
└── entrypoint.py    cli_entrypoint: logging, faulthandler, one-line errors
```

## Where to look

| When you look for | Look in |
|---|---|
| The pipeline flow and the step numbers | `README.md` ("How it works") |
| Stage 1: URL to transcript, diarization, speaker turns | `docs/transcription.md` |
| Stage 2: numbering, LLM call, cache key, validation, chunk fields | `docs/llm-ingestion.md` |
| The chunk contract, stage 3, Qdrant, tag normalization | `docs/indexing.md` |
| The point vectors and payload | `domain/indexing.py` |
| The Qdrant collection schema | `infrastructure/vector_index/qdrant_index.py` |
| The rule-based stage 2 design (not built, not used) | `docs/deterministic-ingestion.md` |
| The segmentation prompt, schema and `PROMPT_VERSION` | `domain/segmentation.py` |
| The adapter that a use case gets, and the LLM providers | `container.py` |
| The behavior of one LLM provider | docstrings in `infrastructure/llm/` |
| In-memory adapters for tests | `tests/fakes.py` |
| The reason for a pinned dependency | comments in `pyproject.toml` |
| The Colab notebook and its install choices | docstring of `notebooks/build_h1_notebook.py` |
| Example transcripts (the only versioned output) | `samples/` |

## Rules

### Architecture

- Keep the dependency rule: `interfaces` → `application` → `domain`.
  `infrastructure` implements the `application` ports.
- Do not import `infrastructure`, `interfaces`, `config` or third-party SDKs in
  `domain` or `application`.
- Get use cases from `container` in `interfaces/` and `utils/`. Do not import
  `infrastructure` there. Do not import `interfaces` in `utils/`.
- Inject by constructor, by hand. Do not add a DI framework.
- Import heavy adapters (WhisperX, torch, LLM SDKs, FlagEmbedding, qdrant-client)
  inside the factories of `container.py`, not at module top.
- Write a new script as a module in `interfaces/cli/`, with a `main()` decorated with
  `cli_entrypoint` and `if __name__ == "__main__"`.
- To add an LLM provider: write an adapter in `infrastructure/llm/`, add a branch in
  `container.build_llm()` and add its name to `LLM_PROVIDERS`.

Code to imitate: `application/use_cases/build_chunks.py` with
`tests/test_build_chunks.py` for a use case, and
`infrastructure/llm/openrouter_provider.py` with `tests/test_llm_providers.py` for an
adapter.

### Do not break these

- Do not change `CHUNK_NAMESPACE` or the string that `chunk_id()` hashes. Qdrant uses
  the chunk IDs as point IDs.
- Do not upgrade `torch` (`2.8.0+cu126`) or `ctranslate2` (`4.5.0`) without a real model
  load on the Windows machine. Other versions break there (see `pyproject.toml`).
- Keep `platform_system == 'Windows'` in the markers. `sys_platform` breaks the lock.
- Do not move `_register_cuda_dlls()` below the whisperx imports.
- Do not simplify the `FORMATS` loop of yt-dlp. If YouTube returns 403 on every format,
  upgrade yt-dlp.
- Do not abort the pipeline when diarization or the GPU is not available. Continue
  without diarization, or on the CPU.
- Do not edit `notebooks/h1_diarization_check.ipynb` by hand. After any change under
  `startup_interviews_rag/` (also a comment), run `build_h1_notebook.py`.
- Do not edit generated files: `audio/`, `transcripts/`, `meta/`,
  `numbered_transcripts/`, `segments/`, `chunks/`.
- Use `poetry add <package>`. Do not use `pip install`. Python is 3.11 or 3.12.
- Do not add a second step numbering. Cite steps as in the README (`2.3`, `3.1`).

### Language and style

- Write everything in English: identifiers, comments, docstrings, log messages,
  `--help`, errors, fixed labels, and all Markdown.
- Use Spanish only for data: transcripts, the data values of the segmentation prompt,
  and what the LLM generates. When a doc quotes Spanish data, add an English gloss.
- Use only ASCII in `print` and log output. The Windows console uses cp1252.
- Write comments, docstrings and Markdown in ASD-STE100 (Simplified Technical
  English). `docs/transcription.md` is an example. The main rules:
  - Instructions have 20 words at most, descriptions 25. Paragraphs have six sentences
    at most.
  - Use the active voice and simple tenses (present, past, future).
  - Do not use `-ing` forms as nouns or adjectives. Do not use phrasal verbs.
  - Use one word for one meaning, every time. Keep the articles.
  - Write instructions in the imperative, one action for each sentence.

  | Bad | Good |
  |---|---|
  | The cache has been set up so that reruns are skipped. | The cache stores the response. A rerun does not call the LLM. |
  | Handles the chunking of episodes. | Cuts an episode into chunks. |

### Before you call a change done

1. Run `poetry run ruff format .` and `poetry run ruff check . --fix`.
2. Run `poetry run pytest`. Tests use no network and no models.
3. If you changed the chunking and `segments/<id>.json` exists, run `ingest.py <id>`.
   It uses the cached segmentation and makes no LLM call. Read `chunks/<id>.json`.
4. Find the doc in `docs/` that describes the changed behavior. Update it in the same
   change. Also check the README's "How it works" and this file.

### How to maintain this file

- Put rules in this file, and project knowledge in `docs/` or in code comments.
- When the user corrects a mistake that can occur again, propose a rule for this file.
- Do not save project knowledge in local memory. Write it in `docs/` or in the code.

## Commands

```bash
# Stage 1: URL -> meta/<id>.json + transcripts/<id>.json (--model tiny --force for fast tests)
poetry run python startup_interviews_rag/interfaces/cli/transcribe.py "https://www.youtube.com/watch?v=..." --language es --min-speakers 2

# Stage 2: transcripts/<id>.json -> chunks/<id>.json (no id: every transcript)
poetry run python startup_interviews_rag/interfaces/cli/ingest.py <id> [--provider openrouter] [--model ...] [--max-turn-words 150] [--force]

# Stage 3: chunks/<id>.json -> points in Qdrant (no id: every chunks file). Qdrant first.
docker compose up -d
poetry run python startup_interviews_rag/interfaces/cli/index.py <id> [--qdrant-url ...]

# Check query on Qdrant: the best chunks for a question
poetry run python startup_interviews_rag/utils/search_index.py "<question>" [--limit 5]

# transcripts/<id>.json -> human-readable Markdown
poetry run python startup_interviews_rag/utils/human_transcripts.py transcripts/<id>.json --timestamps

# Rebuild the Colab notebook
poetry run python notebooks/build_h1_notebook.py

# Where turns change with another --min-words (segments saved by the Colab notebook)
poetry run python notebooks/min_words_diff.py transcripts/<id>.overlapping.segments.json

poetry run pytest
poetry run ruff format .
poetry run ruff check . --fix
```

To debug a crash, do not pipe the output (`| tail`). A pipe hides the exit code and the
buffered output of a native crash. Use `PYTHONUNBUFFERED=1` and `${PIPESTATUS[0]}`.
Transcription runs in the CLI process, so a CTranslate2 segfault stops the CLI.

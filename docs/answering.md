# Stage 4: answers

How a question becomes an answer with citations. The input is a question and the
last messages of the conversation. The output is a stream: first the numbered
sources, then the text of the answer with `[n]` markers that point to the sources.

## Commands

```bash
docker compose up -d    # the local Qdrant, with the episodes of stage 3

# The API on localhost:8000. Use one worker: each worker loads its own BGE-M3.
poetry run uvicorn startup_interviews_rag.interfaces.api.app:create_app --factory --port 8000

# One question, with the events as they arrive ("How did Nautal get its first boats?")
curl -N localhost:8000/api/chat -H 'content-type: application/json' \
  -d '{"messages":[{"role":"user","parts":[{"type":"text","text":"¿Cómo consiguió Nautal sus primeros barcos?"}]}]}'
```

When the API starts, it loads BGE-M3 in a background thread. The load takes about
10 s when the model is in the Hugging Face cache. Until the load ends,
`GET /api/health` returns 503 and a question gets 503.

If the load fails (for example, no network for the first download), the API stays
up and tries again. The delay starts at 5 s and doubles after each failure, to a
maximum of 5 min. Each failure writes an `ERROR` log line that starts with
`the warm-up failed`: an alert of the monitoring can read it. Until a load
succeeds, the web works, and a question gets a Spanish message that says that the
search is not available.

The web app in `web/` uses this API. `docs/deployment.md` tells how to run the two
with Docker.

## Diagram

```mermaid
flowchart TD
    Q["Question + last messages"] --> H{"History?"}
    H -->|yes| R["4.1 Rewrite<br/>one standalone query"]
    H -->|no| S
    R --> S["4.2 Retrieve<br/>BGE-M3 + Qdrant, RRF, k = 8"]
    S -->|no chunk| F["Fixed sentence<br/>no LLM call"]
    S --> G["4.3 Generate<br/>streamed text with [n]"]
    G --> A["4.4 API<br/>AI SDK UI message stream"]
    F --> A
```

## Steps

The code is in `application/use_cases/answer_question.py` and
`application/use_cases/retrieve_sources.py`. The prompts, the limits of the history
and the marker rules are in `domain/answering.py`.

### 4.1 Rewrite a follow-up question

A follow-up question such as "¿Y cuánto les costó?" ("And how much did it cost
them?") does not name its topic, so a search with it finds the wrong chunks. When the
conversation has earlier messages, one LLM call (`generate_structured`, schema
`{"query": string}`) rewrites the question as one standalone query. The search uses
that query. The answer prompt gets the original question.

A first question goes to the search as it is, with no LLM call.

The history has the last 6 messages at most. Each message is cut to 2,000
characters. The browser sends the history, so these limits also limit the cost of a
call. The assistant messages lose their `[n]` markers, because the numbers point to
the sources of an earlier answer. An answer that the user stopped, or that failed
before its first word, comes as an empty assistant message. The LLM APIs refuse
empty content, so the API removes the empty message and its question.

### 4.2 Retrieve the sources

BGE-M3 embeds the query, and Qdrant fuses the three vectors of each chunk with RRF
(`dense_text`, `questions` and `sparse`, see [`indexing.md`](indexing.md)). The best 8
chunks become the sources, numbered 1 to 8 for this answer. `RETRIEVAL_K` changes the
number.

A source holds the episode, the main speaker (the first entry of `speakers`), the
chunk title, the start second and the YouTube URL at that second. It also holds the
`text_display` of the chunk, which the model reads. The web does not get that text.

When the collection returns no chunk, the answer is one fixed Spanish sentence, and
there is no LLM call.

### 4.3 Generate the answer

The model gets a system prompt, the history, and one user message with the numbered
sources and the question. The prompt tells the model to:

- use only the sources,
- cite each statement with the numbers of its sources, for example `[2]` or `[1][3]`,
- say so when the sources do not answer the question,
- answer in the language of the question,
- name the person and the company of each experience,
- attribute a statement to a person only when the source makes it clear. Diarization
  can put a question of the host in the turn of the guest.

The answer is streamed text. The default model is `claude-opus-5-5` at effort `low`.
`ANSWER_MODEL` and `ANSWER_EFFORT` change them, and `LLM_PROVIDER` picks the
provider. `LLM_MODEL` stays for the ingestion. Bump `ANSWER_PROMPT_VERSION` when a
prompt changes.

The cost of one question is about 0.05 USD: about 7,000 input tokens and 800 output
tokens.

`LLM_PROVIDER=offline` needs no API key and makes no LLM call. The rewrite keeps the
question as it is. The answer is a list of the best four sources, each with its speaker,
its title and its marker, after one sentence that says that no language model wrote it.
Use it for a demo or a test of the web without a key.

### 4.4 The API

`interfaces/api/app.py` is a FastAPI app with two routes.

| Route | Result |
|---|---|
| `GET /api/health` | 200 `{"status": "ok"}` when the model is loaded. Before, 503 `{"status": "loading"}`; after a failed load, 503 `{"status": "unavailable"}`. |
| `POST /api/chat` | The answer, as the AI SDK UI message stream, version 1. |

The body of `POST /api/chat` is the body that `useChat` of the AI SDK sends. The API
reads `messages`: each message has a `role` and a list of `parts`, and the `text`
parts make its text. The last message is the question.

The response is SSE, with the header `x-vercel-ai-ui-message-stream: v1`. Each event
is `data: <json>` and a blank line:

1. `start`, with a message ID.
2. `data-sources`, with the list of sources (`number`, `chunk_id`, `video_id`,
   `episode_title`, `published`, `speaker`, `company`, `title`, `start`, `url`).
3. `text-start`, then one `text-delta` for each piece of text, then `text-end`.
4. `finish`, then `data: [DONE]`.

When the LLM fails after the start, an `error` part with a Spanish message comes in
the place of `text-end` and `finish`. When the client closes the connection, the API
closes the LLM stream, so an abandoned answer stops its cost.

The API checks each question in this order. Each error body is a Spanish sentence in
plain text, and the web shows it as it is.

| Check | Status | Setting (default) |
|---|---|---|
| The body is larger than the limit | 413 | `MAX_BODY_BYTES` (64,000) |
| The body is not a chat request, or the question is empty or has more than 500 characters | 400 | |
| The client asked too many questions in the last 60 s | 429 | `RATE_LIMIT_PER_MINUTE` (5) |
| The model is not loaded | 503 | |
| The API answered too many questions today (UTC) | 503 | `DAILY_QUESTION_LIMIT` (300) |
| The search failed (Qdrant is not reachable) | 503 | |

The counters are in memory. The API runs one process, so it needs no store. A
restart sets the counters to zero. The client address comes from `X-Forwarded-For`
only when the request comes from an address in `TRUSTED_PROXIES` (default
`127.0.0.1`). Other clients cannot send a false address.

The API writes one log line for each question: the query, the first characters of
each chunk ID and the time to the sources. It does not write the IP address.

## Evaluation

`evaluation/questions.json` holds 44 questions in Spanish, with an English gloss. Each
question has the video and the second where an episode answers it, and a kind:

- `topic`: a general question, such as "how do I get my first customers?".
- `fact`: a question about one fact of one episode.
- `attribution`: a question about who said or did a thing. Diarization can put the
  words of the host in the turn of the guest, so these questions measure that risk.

Some questions use the correct spelling of a word that the transcription spelled
wrong ("El Bulli", "Karpathy", "Kfund").

```bash
poetry run python startup_interviews_rag/utils/evaluate_retrieval.py [--k 8] [--kind attribution]
```

The tool runs the retrieval of step 4.2 for each question, with no LLM call. A source
is a hit when it is a chunk of the expected video and its `[start, end]`, with a
margin of 30 s, holds the expected second. The tool prints the rank of the first hit
for each question, then hit@1, hit@3, hit@k and the mean reciprocal rank (MRR).

First numbers (2026-12-03, k = 8). Only the Nautal episode (`yOLw6ncCJwY`, 17
questions) was indexed, so the questions of the other nine episodes are misses:

| Questions | hit@1 | hit@3 | hit@8 | MRR |
|---|---|---|---|---|
| Nautal only (17) | 0.76 | 1.00 | 1.00 | 0.85 |
| All (44) | 0.30 | 0.39 | 0.39 | 0.33 |

k stays at 8. Measure again when the ten episodes are indexed. A person reads a
sample of the answers too, because this tool does not measure the LLM.

## Decisions

- **The answer is text with markers, not structured output.** The text streams as
  the model writes it, and a marker becomes a link as soon as it arrives. The web
  makes a link only for a number that is in the sources of that answer.
- **The sources come before the text.** The web can show the sources while the model
  writes, and each marker has its source when it arrives.
- **The prompts are in English, and the answer is in Spanish.** The model answers in
  the language of the question.
- **The model loads when the API starts.** The first user does not wait for the
  load. A lock lets one embedding run at a time, because the threads of the API share
  one model.

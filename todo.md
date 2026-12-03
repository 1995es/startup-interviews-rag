# To do: open risks of stage 4

The code review of stage 4 (2026-12-03) found these risks. Nobody saw them occur:
they come from a static read of the code. Most of them touch the cost of the LLM or
the question limits. Line numbers are for the stage 4 branch after the review
fixes.

## 1. LLM cost and question limits

### 1.1 A stuck LLM holds a worker for a long time

- **Where:** `infrastructure/llm/openrouter_provider.py:32` (`TIMEOUT_S = 30 * 60`),
  `infrastructure/llm/anthropic_provider.py:38` (the SDK default: 10 min, 2
  retries).
- **What occurs:** the chat route uses the timeouts of stage 2, which are long for
  a batch job. When the LLM does not answer, one request holds a thread of the
  thread pool for up to 30 min. Many stuck requests can fill the pool.
- **Possible fix:** give the answer path its own short timeout (about 60 s) and
  fewer retries. Then the request fails fast: 503 `search_failed` for the rewrite,
  or the `error` part of the stream for the answer.

### 1.2 The limits count a question before its result is known

- **Where:** `interfaces/api/app.py:135-147`.
- **What occurs:**
  - `rate.allow()` counts a question that then gets 503 `not_ready` or
    `unavailable`. During the first download of the model, a user who tries again
    gets 429.
  - `daily.take()` counts a question that then fails with `search_failed` or with
    an LLM error. An outage of the LLM or of Qdrant uses the shared daily limit.
- **Possible fix:** check readiness before `rate.allow()`. Give the daily slot
  back when the search fails before the first delta.

### 1.3 The daily limit is global

- **Where:** `interfaces/api/limits.py` (`DailyLimit`), `DAILY_QUESTION_LIMIT` (300).
- **What occurs:** one client at 5 questions a minute uses all 300 questions in one
  hour. Some IPv6 addresses in one /64 do it faster. After that, all visitors get
  503 `daily` until midnight UTC.
- **Status:** KTD9 of the plan accepted this. Look at it again before the demo gets
  public traffic.
- **Possible fix:** a daily limit for each client in addition to the global limit,
  or Cloudflare Turnstile (out of scope in the plan).

### 1.4 IPv6 clients can share one rate bucket

- **Where:** `deploy/compose.yaml:37` and `:62` (an IPv4 network,
  `TRUSTED_PROXIES` 172.30.0.0/24).
- **What occurs:** if the domain has an AAAA record and the Docker proxy forwards
  IPv6, Caddy sees the gateway 172.30.0.1 as the client. Then all IPv6 visitors
  share one window of 5 questions a minute. This depends on the network of the VPS
  and was not verified.
- **Possible fix:** enable IPv6 on the Docker network, or publish the ports of
  Caddy in host network mode. Check the client address in the Caddy log.

### 1.5 Other sites can send questions through the browsers of their visitors

- **Where:** `interfaces/api/app.py:165` (`json.loads` of the body).
- **What occurs:** the API reads the body as JSON for all `Content-Type` values and
  does not check `Origin`. A third-party page can send questions from the browsers
  of its visitors, so each question comes from a different IP. There are no cookies
  and no session, so no user data is at risk. The daily limit caps the cost.
- **Possible fix:** accept only `Content-Type: application/json` (a cross-origin
  request with it needs a CORS preflight, which the API refuses). Optionally, check
  `Origin` against `SITE_DOMAIN`.

### 1.6 An embedder crash gives a 500 after it takes the daily slot

- **Where:** `interfaces/api/app.py:142-145`.
- **What occurs:** `chat` catches only `StartupInterviewsRagError`. An error such as
  an out-of-memory error or a `RuntimeError` from BGE-M3 that the adapter does not
  wrap gives a 500 with no Spanish message. The question already took a daily slot.
- **Possible fix:** catch `Exception` there too, log it, and return 503
  `search_failed`.

## 2. Answer correctness

### 2.1 OpenRouter: a failed stream can look complete

- **Where:** `infrastructure/llm/openrouter_provider.py:95-115`.
- **What occurs:** a stream that ends with `finish_reason` `error` in an HTTP 200
  raises no exception. The code checks only `content_filter`. The web then gets
  `text-end` and `finish` for a cut answer, in place of the `error` part.
  OpenRouter is not the default provider.
- **Possible fix:** raise `LLMError` for `finish_reason` `error`, and for `length`
  if a cut answer must show as an error.

### 2.2 Anthropic: the server fallback during a stream is not verified

- **Where:** `infrastructure/llm/anthropic_provider.py:100` (`fallbacks="default"`).
- **What occurs:** nobody checked what the API sends when a fallback starts in the
  middle of a stream. It is possible that deltas repeat or mix.
- **Possible fix:** read the API documentation for fallbacks with streaming, and add
  a test with a recorded stream.

## 3. Errors for the client

### 3.1 All the 503 errors look the same to a machine

- **Where:** `docs/answering.md:145-147`, `interfaces/api/app.py`.
- **What occurs:** the daily limit, `not_ready`, `unavailable` and `search_failed`
  all return 503. Only the Spanish text is different. There is no `Retry-After`
  header.
- **Possible fix:** add `Retry-After` (seconds to midnight UTC for `daily`, a few
  seconds for `not_ready`) and an error code header for the monitoring.

## 4. Maintenance

### 4.1 `ingest.py --provider` offers `offline`

- **Where:** `container.py:36` (`LLM_PROVIDERS`), `interfaces/cli/ingest.py:66`.
- **What occurs:** `offline` is an answer provider only. Stage 2 offers it, and it
  always fails with the segmentation schema.
- **Possible fix:** a separate `ANSWER_PROVIDERS` tuple.

### 4.2 Decision: keep `LLM_PROVIDER=offline` in a public demo?

- **Where:** `infrastructure/llm/offline_provider.py`, `docs/answering.md`.
- **What occurs:** the plan did not ask for this provider. It lists the best
  retrieved parts with their markers, and its first line says that no model wrote
  the answer. It is useful for a demo without a key.
- **Decision:** keep it, or remove it.

### 4.3 `offline_provider` depends on the prompt format

- **Where:** `infrastructure/llm/offline_provider.py:37` (a regex on the header of
  `domain/answering._source_block`).
- **What occurs:** a change of the source header breaks the offline provider with no
  error.
- **Possible fix:** a test that builds a block with `context_block` and parses it
  with the offline provider.

### 4.4 Unused code

- **Where:** `domain/answering.py:21` (`ANSWER_PROMPT_VERSION`) and `:125`
  (`citation_numbers`, used only by a test).
- **Possible fix:** remove them, or write `ANSWER_PROMPT_VERSION` in the log line of
  each answer.

### 4.5 The YouTube API script can fail with no message

- **Where:** `web/lib/youtube-player.ts:116-131` (`loadYouTubeApi`).
- **What occurs:** the promise never rejects. If an ad blocker or the network
  stops the `iframe_api` script, the panel stays an empty grey box. `apiPromise`
  does not reset, so the page does not try again.
- **Possible fix:** reject on the `error` event of the script and after a timeout,
  reset `apiPromise`, and show "Ver en YouTube" (watch on YouTube) in the panel.

### 4.6 The copy button does not catch a clipboard error

- **Where:** `web/components/selection-share.tsx:65`.
- **What occurs:** `navigator.clipboard.writeText` can reject (the page has no
  focus, or no permission). The rejection has no handler, and the button shows
  nothing. LinkedIn no longer uses the clipboard.
- **Possible fix:** try/catch around `writeText`; show "Copiado" only on success.

## 5. Tests that do not exist yet

- [ ] The body limit for a body with no `Content-Length` (chunked). The only 413 test
  sends `Content-Length`, so the loop in `_read_body` (`app.py:199`) never runs in a
  test.
- [ ] `RateLimiter._sweep`, when there are more than `SWEEP_ABOVE` clients.
- [ ] `AnswerQuestion._rewrite`: an empty rewrite falls back to the question; an
  `LLMError` of the rewrite gives 503 `search_failed`.
- [ ] A request ends in a limited time when the LLM is stuck (depends on 1.1).

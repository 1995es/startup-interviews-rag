"""The AI SDK UI message stream protocol, version 1 (step 4.4 of
docs/answering.md). `useChat` with `DefaultChatTransport` reads it as is.

Each part is one SSE event: `data: <json>` and a blank line. The order is
`start`, `data-sources`, `text-start`, `text-delta` (many), `text-end`,
`finish`, then `data: [DONE]`. A failure after `start` sends an `error`
part in the place of `finish`.
"""

import json
import logging
from collections.abc import Iterator

log = logging.getLogger(__name__)

HEADERS = {
    "x-vercel-ai-ui-message-stream": "v1",
    "Cache-Control": "no-cache",
    # Caddy and nginx must not buffer the events.
    "X-Accel-Buffering": "no",
}
MEDIA_TYPE = "text/event-stream"
TEXT_ID = "text-1"


def event(part: dict | str) -> str:
    data = part if isinstance(part, str) else json.dumps(part, ensure_ascii=False)
    return f"data: {data}\n\n"


def encode(
    message_id: str, sources: list[dict], deltas: Iterator[str], error_text: str
) -> Iterator[str]:
    """The events of one answer. An exception of `deltas` becomes an `error`
    part with `error_text`. Closing this iterator closes `deltas`, so an
    abandoned answer stops the LLM stream."""
    try:
        yield event({"type": "start", "messageId": message_id})
        yield event({"type": "data-sources", "data": sources})
        yield event({"type": "text-start", "id": TEXT_ID})
        try:
            for delta in deltas:
                if delta:
                    yield event({"type": "text-delta", "id": TEXT_ID, "delta": delta})
        except Exception as exc:  # noqa: BLE001 - every failure ends the stream the same way
            log.warning("answer stream failed: %s", ascii(str(exc)))
            yield event({"type": "error", "errorText": error_text})
        else:
            yield event({"type": "text-end", "id": TEXT_ID})
            yield event({"type": "finish"})
        yield event("[DONE]")
    finally:
        close = getattr(deltas, "close", None)
        if close:
            close()

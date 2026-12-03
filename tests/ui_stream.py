"""Helpers to read the UI message stream of the API."""

import json


def parts(events) -> list:
    """The JSON of each event, and "[DONE]" as it is."""
    out = []
    for e in events:
        assert e.startswith("data: ") and e.endswith("\n\n")
        data = e[len("data: ") : -2]
        out.append(data if data == "[DONE]" else json.loads(data))
    return out

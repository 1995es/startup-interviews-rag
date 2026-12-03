from startup_interviews_rag.interfaces.api.ui_stream import encode
from ui_stream import parts

SOURCES = [{"number": 1, "video_id": "a"}, {"number": 2, "video_id": "b"}]


def test_parts_come_in_the_order_of_the_protocol():
    got = parts(encode("msg-1", SOURCES, iter(["Ho", "la ñ"]), "fallo"))

    assert got == [
        {"type": "start", "messageId": "msg-1"},
        {"type": "data-sources", "data": SOURCES},
        {"type": "text-start", "id": "text-1"},
        {"type": "text-delta", "id": "text-1", "delta": "Ho"},
        {"type": "text-delta", "id": "text-1", "delta": "la ñ"},
        {"type": "text-end", "id": "text-1"},
        {"type": "finish"},
        "[DONE]",
    ]


def test_failure_after_one_delta_sends_an_error_part_and_no_finish():
    def deltas():
        yield "Ho"
        raise RuntimeError("boom")

    got = parts(encode("msg-1", SOURCES, deltas(), "No he podido terminar."))

    assert got[3] == {"type": "text-delta", "id": "text-1", "delta": "Ho"}
    assert got[4] == {"type": "error", "errorText": "No he podido terminar."}
    assert got[5] == "[DONE]" and len(got) == 6
    assert {"type": "finish"} not in got


def test_closing_the_events_closes_the_deltas():
    closed = []

    def deltas():
        try:
            yield "Ho"
            yield "la"
        finally:
            closed.append(True)

    events = encode("msg-1", [], deltas(), "x")
    for _ in range(4):  # start, data-sources, text-start, first delta
        next(events)
    events.close()

    assert closed == [True]

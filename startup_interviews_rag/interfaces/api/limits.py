"""The limits of the API (step 4.4 of docs/answering.md). The counters are
in memory: the API runs one process, and a restart sets them to zero."""

import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, date, datetime

WINDOW_S = 60.0
# Above this number of clients, each check removes the clients with no
# recent question, so the memory stays small.
SWEEP_ABOVE = 10_000


class RateLimiter:
    """At most `limit` questions in any 60 s for each client (a sliding window)."""

    def __init__(self, limit: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._limit = limit
        self._clock = clock
        self._times: dict[str, deque[float]] = {}

    def allow(self, client: str) -> bool:
        """True, and the question counts, when the client is under the limit."""
        now = self._clock()
        if len(self._times) > SWEEP_ABOVE:
            self._sweep(now)
        times = self._times.setdefault(client, deque())
        while times and now - times[0] >= WINDOW_S:
            times.popleft()
        if len(times) >= self._limit:
            return False
        times.append(now)
        return True

    def _sweep(self, now: float) -> None:
        self._times = {
            client: times
            for client, times in self._times.items()
            if times and now - times[-1] < WINDOW_S
        }


def utc_today() -> date:
    return datetime.now(UTC).date()


class DailyLimit:
    """At most `limit` questions in one UTC day, for all the clients together.
    The count starts again at midnight UTC."""

    def __init__(self, limit: int, today: Callable[[], date] = utc_today) -> None:
        self._limit = limit
        self._today = today
        self._day = today()
        self._count = 0

    def take(self) -> bool:
        """True, and the question counts, when the day is under the limit."""
        day = self._today()
        if day != self._day:
            self._day, self._count = day, 0
        if self._count >= self._limit:
            return False
        self._count += 1
        return True

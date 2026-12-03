from datetime import date

from startup_interviews_rag.interfaces.api.limits import DailyLimit, RateLimiter


class Clock:
    def __init__(self, value=0.0):
        self.value = value

    def __call__(self):
        return self.value


def test_sixth_question_in_one_minute_is_refused_and_allowed_after_the_window():
    clock = Clock()
    limiter = RateLimiter(5, clock)

    assert [limiter.allow("1.2.3.4") for _ in range(6)] == [True] * 5 + [False]
    assert limiter.allow("5.6.7.8")
    clock.value = 60.0
    assert limiter.allow("1.2.3.4")


def test_refused_questions_do_not_count():
    clock = Clock()
    limiter = RateLimiter(1, clock)
    limiter.allow("a")
    clock.value = 30.0
    assert not limiter.allow("a")
    clock.value = 60.0
    assert limiter.allow("a")


def test_daily_limit_starts_again_on_the_next_utc_day():
    day = [date(2026, 12, 3)]
    limit = DailyLimit(2, lambda: day[0])

    assert [limit.take(), limit.take(), limit.take()] == [True, True, False]
    day[0] = date(2026, 12, 4)
    assert limit.take()

"""FixedWindowRateLimiter (research.md R6): 3 voice notes per minute per user."""

from __future__ import annotations

from datetime import timedelta

import pytest

from finanzas.api.errors import RateLimitedError
from finanzas.api.rate_limit import FixedWindowRateLimiter
from tests.fakes import FakeClock


def limiter(clock: FakeClock) -> FixedWindowRateLimiter:
    return FixedWindowRateLimiter(max_attempts=3, window=timedelta(minutes=1), now=clock.now)


def test_allows_up_to_the_limit_then_reports_retry_after() -> None:
    clock = FakeClock()
    limit = limiter(clock)
    for _ in range(3):
        limit.hit("user-1")

    clock.advance(timedelta(seconds=20))
    with pytest.raises(RateLimitedError) as exc:
        limit.hit("user-1")
    assert exc.value.retry_after_seconds == 40


def test_window_restarts_after_it_expires() -> None:
    clock = FakeClock()
    limit = limiter(clock)
    for _ in range(3):
        limit.hit("user-1")

    clock.advance(timedelta(minutes=1))
    limit.hit("user-1")  # does not raise


def test_keys_are_independent() -> None:
    clock = FakeClock()
    limit = limiter(clock)
    for _ in range(3):
        limit.hit("user-1")

    limit.hit("user-2")  # does not raise

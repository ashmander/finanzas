"""Small in-memory fixed-window rate limiter.

Used for login attempts (001 research.md R5, keyed by client IP + normalized email) and voice
notes per user (002 research.md R6). Single-process only, which matches the monolith
deployment (constitution VIII); swap for a shared store if the API is ever scaled out.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from finanzas.api.errors import RateLimitedError


class FixedWindowRateLimiter:
    def __init__(
        self, *, max_attempts: int, window: timedelta, now: Callable[[], datetime]
    ) -> None:
        self._max = max_attempts
        self._window = window
        self._now = now
        self._lock = threading.Lock()
        self._attempts: dict[str, tuple[datetime, int]] = {}

    def hit(self, key: str) -> None:
        """Register an attempt; raise RateLimitedError if the key exceeded the limit."""
        now = self._now()
        with self._lock:
            started, count = self._attempts.get(key, (now, 0))
            if now - started >= self._window:
                started, count = now, 0
            if count >= self._max:
                retry = (started + self._window - now).total_seconds()
                raise RateLimitedError(max(1, math.ceil(retry)))
            self._attempts[key] = (started, count + 1)
            self._evict_expired(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)

    def _evict_expired(self, now: datetime) -> None:
        if len(self._attempts) < 1024:
            return
        expired = [k for k, (s, _) in self._attempts.items() if now - s >= self._window]
        for k in expired:
            del self._attempts[k]


# Name kept for the login flow (001).
LoginRateLimiter = FixedWindowRateLimiter

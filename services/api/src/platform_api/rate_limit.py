"""Rate limits: requests per minute, for each operation and caller.

Counted in this process's memory: with several processes, each allows the full limit.
Move the counts to a shared store before scaling out.
"""

import math
import time
from collections.abc import Callable

from platform_api.problems import rate_limited

WINDOW_S = 60
MAX_TRACKED = 10_000
"""Finished windows are dropped once this many are tracked."""

LIMITS = {
    "ai_consent": 10,
    # By client IP address (before anyone is signed in):
    "anonymous": 30,
    "signup": 10,
    "config": 60,
    "login": 10,
    "forgot": 5,  # each may send an email
    "reset": 10,
    # By user or device:
    "comment": 20,
    "username": 5,  # each change is judged: a paid call
    "share": 30,
    "search": 60,
    "views": 60,
    "app_events": 60,
    "report": 20,
    "appeal": 5,
    "push_token": 60,  # on every sign-in and token change: rarely
    "sparks": 30,  # buying and spending: cheap, but each writes the ledger
    "email_code": 5,  # each may send an email
    "email_change": 5,
    "email_confirm": 10,
    "password_change": 5,
    "nudge": 10,  # each text is judged: a paid call
    "vision": 5,  # each voice note is transcribed: a paid call
    "spawn_action": 30,  # try again, pick: cheap, but each moves the pipeline
}


class RateLimiter:
    def __init__(
        self, enabled: bool = True, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._enabled = enabled
        self._clock = clock
        self._windows: dict[tuple[str, str], tuple[float, int]] = {}
        """(operation, caller) -> when its window ends, and its requests so far."""

    def hit(self, operation: str, caller: str) -> None:
        """Count a request. Raises a 429 Problem if it's over the limit."""
        limit = LIMITS[operation]
        if not self._enabled:
            return
        now = self._clock()
        if len(self._windows) >= MAX_TRACKED:
            self._windows = {k: w for k, w in self._windows.items() if w[0] > now}
        key = (operation, caller)
        ends, count = self._windows.get(key, (0.0, 0))
        if ends <= now:
            ends, count = now + WINDOW_S, 0
        if count >= limit:
            raise rate_limited(max(1, math.ceil(ends - now)))
        self._windows[key] = (ends, count + 1)

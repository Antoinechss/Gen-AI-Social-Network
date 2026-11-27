"""Time budgets for tests: no fixed sleeps, generous scalable timeouts.

Prefer waiting on an event. When a condition can only be polled (a Temporal query,
eventually consistent schedule listing), use `wait_until`. Every timeout is
multiplied by GENAI_TEST_TIMEOUT_SCALE (default 1; e.g. 3 on a slow machine).
"""

import asyncio
import os
from collections.abc import Awaitable, Callable

DEFAULT_TIMEOUT_S = 30.0
POLL_INTERVAL_S = 0.05


def timeout_scale() -> float:
    raw = os.environ.get("GENAI_TEST_TIMEOUT_SCALE", "1")
    try:
        scale = float(raw)
    except ValueError:
        raise ValueError(
            f"GENAI_TEST_TIMEOUT_SCALE must be a number, got {raw!r}"
        ) from None
    if scale <= 0:
        raise ValueError(f"GENAI_TEST_TIMEOUT_SCALE must be > 0, got {raw!r}")
    return scale


def scaled(seconds: float = DEFAULT_TIMEOUT_S) -> float:
    return seconds * timeout_scale()


async def wait_for_event(
    event: asyncio.Event, what: str, timeout: float = DEFAULT_TIMEOUT_S
) -> None:
    budget = scaled(timeout)
    try:
        await asyncio.wait_for(event.wait(), budget)
    except TimeoutError:
        raise AssertionError(
            f"timed out after {budget:g}s waiting for {what}"
        ) from None


async def wait_until(
    condition: Callable[[], Awaitable[bool]],
    what: str,
    timeout: float = DEFAULT_TIMEOUT_S,
    poll: float = POLL_INTERVAL_S,
) -> None:
    """Poll `condition` until it returns True; fail with a clear message on timeout."""
    budget = scaled(timeout)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + budget
    while not await condition():
        if loop.time() >= deadline:
            raise AssertionError(f"timed out after {budget:g}s waiting for {what}")
        await asyncio.sleep(poll)

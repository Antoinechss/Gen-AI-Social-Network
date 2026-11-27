import asyncio

import pytest

from tests.timing import scaled, timeout_scale, wait_for_event, wait_until


def test_scale_defaults_to_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GENAI_TEST_TIMEOUT_SCALE", raising=False)
    assert timeout_scale() == 1
    assert scaled() == 30


def test_scale_multiplies_every_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GENAI_TEST_TIMEOUT_SCALE", "2.5")
    assert scaled(4) == 10


@pytest.mark.parametrize("raw", ["0", "-1", "fast"])
def test_invalid_scale_is_rejected(raw: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GENAI_TEST_TIMEOUT_SCALE", raw)
    with pytest.raises(ValueError, match="GENAI_TEST_TIMEOUT_SCALE"):
        timeout_scale()


def test_wait_until_returns_as_soon_as_condition_holds() -> None:
    calls = 0

    async def third_time_lucky() -> bool:
        nonlocal calls
        calls += 1
        return calls == 3

    asyncio.run(wait_until(third_time_lucky, "three calls", poll=0))
    assert calls == 3


def test_timeouts_fail_with_what_was_awaited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GENAI_TEST_TIMEOUT_SCALE", "0.001")

    async def never() -> bool:
        return False

    with pytest.raises(AssertionError, match="waiting for the moon"):
        asyncio.run(wait_until(never, "the moon", timeout=1))
    with pytest.raises(AssertionError, match="waiting for an event"):
        asyncio.run(wait_for_event(asyncio.Event(), "an event", timeout=1))

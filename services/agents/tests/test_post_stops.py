"""A genial whose posts are stopped makes no post: nothing is paid (ADR 0043)."""

from dataclasses import replace
from datetime import datetime
from uuid import UUID

from tests.helpers import EMBODIED, run, setup


class Stopped:
    def __init__(self, stopped: bool) -> None:
        self.stopped = stopped

    async def is_stopped(self, persona_id: UUID) -> bool:
        return self.stopped

    async def after_drop(self, run_id: str, now: datetime) -> bool:
        return False


def test_a_stopped_genials_run_is_dropped_before_anything_is_paid() -> None:
    fakes = setup(EMBODIED)
    fakes.deps = replace(fakes.deps, post_stops=Stopped(True))
    result = run(EMBODIED, fakes)
    assert result.status == "dropped" and "stopped" in (result.reason or "")
    assert fakes.llm.calls == [] and fakes.media.specs == []


def test_one_that_is_not_stopped_posts_as_usual() -> None:
    fakes = setup(EMBODIED)
    fakes.deps = replace(fakes.deps, post_stops=Stopped(False))
    assert run(EMBODIED, fakes).status == "submitted"

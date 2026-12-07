"""Video days (ADR 0028): the storyline engine asks, the shared calendar and the
budgets decide, and the other days are photo posts."""

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from genai_social.agents.reasoning.storyline import (
    apply_update,
    seed_state,
    wants_video,
)
from genai_social.agents.schemas.loop import PostPlan
from genai_social.fakes.video_days import InMemoryVideoDays
from genai_social.llm.prices import Units
from tests.helpers import DRAFT, EMBODIED, OTHER_CHARACTER, plan, run, setup
from tests.test_metering import Media
from tests.test_storyline import update

MONDAY = date(2026, 11, 30)


def day(n: int) -> date:
    return MONDAY + timedelta(days=n)


def test_the_story_asks_for_video_on_key_beats_and_by_midweek_anyway() -> None:
    state = seed_state(EMBODIED, MONDAY)  # an arc that opens on Monday: a key beat
    assert wants_video(state, MONDAY, ())
    quiet = apply_update(state, update(), day(3))  # building: no beat
    assert not wants_video(None, day(1), ())
    assert wants_video(None, day(2), ())  # the first one by Wednesday
    assert not wants_video(quiet, day(3), (day(2),))  # not two days running
    assert wants_video(None, day(4), (day(0),))  # the second by Friday
    assert not wants_video(state, day(5), (day(0), day(2)))  # two a week


@pytest.mark.parametrize(
    ("affordable", "taken", "expected"),
    [(True, 0, "video"), (False, 0, "image"), (True, 2, "image")],
    ids=["a video day", "over budget", "the day is full"],
)
def test_the_calendar_and_the_budgets_decide_the_format_not_the_model(
    affordable: bool, taken: int, expected: str
) -> None:
    other = "image" if expected == "video" else "video"
    script = [plan().model_copy(update={"format": other})]
    fakes = setup(EMBODIED, *script, *([DRAFT] if expected == "image" else []))
    calendar = InMemoryVideoDays()
    friday = datetime(2026, 12, 4, 12, tzinfo=UTC)
    calendar.days |= {(friday.date(), uuid4()) for _ in range(taken)}
    fakes.media.affordable = affordable
    fakes.deps = replace(fakes.deps, video_days=calendar, clock=lambda: friday)

    result = run(EMBODIED, fakes)

    assert result.context.plan is not None and result.context.plan.format == expected
    assert fakes.media.specs[0].media_type == expected
    prompt = fakes.llm.prompts(PostPlan)[0]
    assert ("dynamic cuts" in prompt) == (expected == "video")
    assert len(calendar.days) == taken + (expected == "video")


@pytest.mark.parametrize(
    ("weekly", "margin", "fits"),
    [("0.25", "0", True), ("0.24", "0", False), ("5", "100", False)],
)
def test_a_video_must_fit_the_weekly_media_and_daily_caps(
    weekly: str, margin: str, fits: bool
) -> None:
    media = Media(media_budget=weekly)
    units = Units(seconds=Decimal(5))  # at USD 0.05 a second then
    pid = OTHER_CHARACTER.core.id
    answer = media.calls.affords(pid, "acme/video", units, margin_eur=Decimal(margin))
    assert asyncio.run(answer) is fits
    assert media.ledger.reservations == {}

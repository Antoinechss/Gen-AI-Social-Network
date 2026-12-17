"""What a nudge brings in comes back in later posts until it has an ending (ADR 0053).
Offline."""

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.hooks import on_post_approved
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.storyline import (
    FOLLOW_UP,
    MAX_FOLLOW_UPS,
    due_follow_up,
    published,
    seed_state,
)
from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import StoryState
from genai_social.fakes.story import InMemoryStoryStore
from tests.helpers import OTHER_CHARACTER, plan, setup
from tests.test_nudges_in_planning import FakeNudges

DAY = date(2026, 12, 2)
NOW = datetime(2026, 12, 2, 9, tzinfo=UTC)


def after(days: int) -> date:
    return DAY + timedelta(days=days)


def nudged(state: StoryState, topic: str = "a parrot moves in") -> StoryState:
    return published(state, plan(topic), DAY, nudged=True)


def return_to(title: str, *, ends: bool = False) -> PostPlan:
    return plan("more of it").model_copy(
        update={"story_link": FOLLOW_UP + title, "ends_thread": ends}
    )


def test_it_comes_back_the_next_day_then_every_other_day_until_it_ends() -> None:
    state = nudged(seed_state(OTHER_CHARACTER, DAY))
    assert due_follow_up(state, DAY) is None  # not the same day
    first = due_follow_up(state, after(1))
    assert first is not None and first.title == "a parrot moves in"
    state = published(state, return_to(first.title), after(1), nudged=False)
    assert due_follow_up(state, after(2)) is None
    again = due_follow_up(state, after(3))
    assert again is not None and again.returns == 1
    state = published(state, return_to(again.title), after(3), nudged=False)
    assert state.follow_ups == ()  # the second return is its ending


def test_a_post_that_gives_it_an_ending_closes_it() -> None:
    state = nudged(seed_state(OTHER_CHARACTER, DAY))
    outline = state.outline
    state = published(
        state, return_to("a parrot moves in", ends=True), after(1), nudged=False
    )
    assert state.follow_ups == () and state.outline == outline


def test_only_a_few_are_kept_open() -> None:
    state = seed_state(OTHER_CHARACTER, DAY)
    for n in range(MAX_FOLLOW_UPS + 2):
        state = nudged(state, f"thing {n}")
    assert [f.title for f in state.follow_ups] == ["thing 2", "thing 3", "thing 4"]


def test_the_next_plan_comes_back_to_what_the_nudge_brought() -> None:
    fakes = setup(OTHER_CHARACTER)
    store = InMemoryStoryStore()
    pid = OTHER_CHARACTER.core.id
    state = seed_state(OTHER_CHARACTER, DAY)
    asyncio.run(store.save_story_state(pid, state, "reflection", "seed", ()))
    nudges = FakeNudges("get a parrot")
    deps = replace(fakes.deps, story=store, nudges=nudges, clock=lambda: NOW)

    def post(at: datetime) -> PostPlan:
        now = replace(deps, clock=lambda: at)
        steps = build_pipeline(OTHER_CHARACTER, now)
        result = asyncio.run(
            run_pipeline(steps, PipelineContext(persona=OTHER_CHARACTER))
        )
        assert result.status == "submitted" and result.context.plan is not None
        request = result.context.publish_request
        assert request is not None
        asyncio.run(on_post_approved(request, OTHER_CHARACTER, now, at=at))
        return result.context.plan

    post(NOW)
    second = post(NOW + timedelta(days=1))
    assert second.story_link == f"{FOLLOW_UP}meal prep"
    assert "comes back to it" in fakes.llm.prompts(PostPlan)[-1]
    version = asyncio.run(store.story_state(pid))
    assert version is not None
    [follow] = version.state.follow_ups
    assert follow.returns == 1 and follow.last_on == after(1)
    assert version.state.outline == state.outline  # no story beat was used up

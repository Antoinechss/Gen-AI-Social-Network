"""The main story leads at least 1 post in 3, and a plan is not a memory (ADR 0053).
Offline."""

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime

from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.storyline import (
    MAIN_ARC,
    main_due,
    not_yet_happened,
    published,
    seed_state,
)
from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import OutlineItem, StoryState, Thread
from genai_social.fakes.story import InMemoryStoryStore
from tests.helpers import OTHER_CHARACTER, plan, setup
from tests.test_nudges_in_planning import FakeNudges

DAY = date(2026, 12, 2)
NOW = datetime(2026, 12, 2, 9, tzinfo=UTC)


def linked(link: str | None) -> PostPlan:
    return plan("x").model_copy(update={"story_link": link})


def aside() -> StoryState:
    state = seed_state(OTHER_CHARACTER, DAY)
    for link in ("thread: a", "thread: b"):
        state = published(state, linked(link), DAY, nudged=False)
    return state


def test_two_posts_aside_and_the_next_one_is_the_main_story() -> None:
    state = seed_state(OTHER_CHARACTER, DAY)
    assert not main_due(published(state, linked("thread: a"), DAY, nudged=False))
    assert main_due(aside())
    assert not main_due(published(aside(), linked(MAIN_ARC), DAY, nudged=False))


def planned_with(state: StoryState, *nudges: str) -> tuple[PostPlan, str]:
    fakes = setup(OTHER_CHARACTER)
    store = InMemoryStoryStore()
    pid = OTHER_CHARACTER.core.id
    asyncio.run(store.save_story_state(pid, state, "reflection", "seed", ()))
    deps = replace(
        fakes.deps, story=store, nudges=FakeNudges(*nudges), clock=lambda: NOW
    )
    steps = build_pipeline(OTHER_CHARACTER, deps)
    result = asyncio.run(run_pipeline(steps, PipelineContext(persona=OTHER_CHARACTER)))
    assert result.context.plan is not None
    return result.context.plan, fakes.llm.prompts(PostPlan)[0]


def test_the_plan_serves_the_main_story_when_it_is_due() -> None:
    made, prompt = planned_with(aside())
    assert made.story_link == MAIN_ARC
    assert "moves it forward" in prompt


def test_a_nudge_is_still_followed_and_serves_the_main_story_too() -> None:
    made, prompt = planned_with(aside(), "get a parrot")
    assert made.story_link == MAIN_ARC
    assert "get a parrot" in prompt and "moves it forward" in prompt


def test_a_thread_note_that_tells_a_planned_event_is_emptied() -> None:
    outline = (
        OutlineItem(
            idea="Only the angry neighbour came to the dinner I invited all to"
        ),
    )
    threads = (
        Thread(title="The angry neighbour", note="He came to the dinner and scowled."),
        Thread(title="The big pot", note="Nobody admits to taking it."),
    )
    kept = not_yet_happened(threads, outline, ["a runaway hen"])
    assert [t.note for t in kept] == ["", "Nobody admits to taking it."]
    told = not_yet_happened(threads, outline, ["the neighbour came to the dinner"])
    assert told == threads

"""A genial lives a life, not a pattern (ADR 0055). Offline."""

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError

from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.own_life import (
    LIFE_LINE,
    LOOK_BACK,
    make_note,
    repeated,
    view,
)
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.storyline import (
    LIFE_REVIEW_DAYS,
    MAIN_ARC,
    apply_life_review,
    life_review_due,
    published,
)
from genai_social.agents.schemas.loop import LOOKING_BACK_KEY, PostPlan
from genai_social.agents.schemas.memory import (
    LifeReview,
    OutlineItem,
    PostNote,
    StoryState,
    StoryUpdate,
    Thread,
)
from genai_social.agents.workflows.models import UpdateStoryInput
from genai_social.agents.workflows.reflection_activities import ReflectionActivities
from genai_social.fakes.story import InMemoryStoryStore
from tests.helpers import OTHER_CHARACTER, plan, season_state, setup
from tests.test_nudges_in_planning import FakeNudges

DAY = date(2026, 12, 2)
NOW = datetime(2026, 12, 2, 9, tzinfo=UTC)


def moment(kind: str, ending: str = "calm", **more: object) -> PostPlan:
    return plan("x").model_copy(
        update={"kind": kind, "ending": ending, "story_link": MAIN_ARC} | more
    )


def note(kind: str, ending: str = "success") -> PostNote:
    return make_note(moment(kind, ending))


def test_the_view_is_short_and_neutral_newest_first() -> None:
    assert view([]) == ""
    text = view(
        [
            make_note(moment("funny", "laughter", mood="silly", place="the stairs")),
            make_note(moment("tender", "warmth", people=("Dona Odete",))),
        ]
    )
    first, second = [line for line in text.splitlines() if line.startswith("- ")]
    assert "kind: tender" in first and "people: Dona Odete" in first
    assert "ended: warmth" in first
    assert "kind: funny" in second and "place: the stairs" in second
    assert "x" not in text.replace("next", "")  # no words of the post, only its kind


def test_three_of_the_last_five_of_one_kind_is_noticed_and_never_advised() -> None:
    two_funny = [note("funny"), note("proud"), note("funny")]
    [found] = repeated(moment("funny"), two_funny)
    assert "3 of your last 5 posts a funny moment" in found
    for advice in ("instead", "try", "should", "must", "rather"):
        assert advice not in found
    assert not repeated(moment("tender"), two_funny)
    # Funny, then four others: it is no longer in the last five.
    assert not repeated(
        moment("funny"),
        [note("funny"), note("good"), note("tender"), note("boring"), note("proud")],
    )


def test_an_ending_that_came_twice_is_noticed_the_third_time() -> None:
    last = [note("funny", "laughter"), note("good", "laughter")]
    [found] = repeated(moment("tender", "laughter"), last)
    assert "ends in laughter, like your last 2 posts" in found
    assert not repeated(moment("tender", "warmth"), last)
    assert not repeated(moment("tender", "laughter"), last[:1])


def test_published_posts_are_kept_for_the_view_eight_at_most() -> None:
    state = season_state(OTHER_CHARACTER)
    for n in range(10):
        state = published(state, moment("funny", people=(f"p{n}",)), DAY)
    assert len(state.recent_posts) == 8
    assert state.recent_posts[-1].people == ("p9",)


def test_a_plan_has_to_say_what_it_has_been_repeating_once_there_are_posts() -> None:
    data = moment("good").model_copy(update={"looking_back": ""}).model_dump()
    with pytest.raises(ValidationError, match="looking_back is required"):
        PostPlan.model_validate(data, context={LOOKING_BACK_KEY: True})
    PostPlan.model_validate(data)  # a recorded plan decodes without it


def planned(state: StoryState, *nudges: str, first: PostPlan) -> tuple[int, str, list]:
    fakes = setup(OTHER_CHARACTER, first)
    store = InMemoryStoryStore()
    asyncio.run(
        store.save_story_state(OTHER_CHARACTER.core.id, state, "reflection", "s", ())
    )
    deps = replace(
        fakes.deps, story=store, nudges=FakeNudges(*nudges), clock=lambda: NOW
    )
    steps = build_pipeline(OTHER_CHARACTER, deps)
    asyncio.run(run_pipeline(steps, PipelineContext(persona=OTHER_CHARACTER)))
    prompts = fakes.llm.prompts(PostPlan)
    return len(prompts), prompts[-1], prompts


def after(*kinds: str) -> StoryState:
    state = season_state(OTHER_CHARACTER)
    endings = ("success", "warmth", "setback", "open")
    for n, kind in enumerate(kinds):
        event = ("win", "comedy", "romance", "setback")[n % 4]
        place = ("a tram", "the roof", "a market", "some beach")[n % 4]
        post = moment(kind, endings[n % len(endings)], event=event, place=place)
        state = published(state, post, DAY)
    return state


def test_the_plan_sees_its_last_posts_and_nothing_pushes_a_kind_of_moment() -> None:
    calls, prompt, _ = planned(after("tender", "boring"), first=moment("good"))
    assert calls == 1
    assert LIFE_LINE in prompt and LOOK_BACK in prompt
    assert "kind: boring" in prompt and "kind: tender" in prompt
    for push in (
        "mishap",
        "absurd",
        "funny, absurd",
        "Escalate",
        "cliffhanger",
        "Be fun",
        "Favour",
        " earned",
        "randomness",
    ):
        assert push not in prompt


def test_a_new_genial_has_nothing_to_look_back_at() -> None:
    _, prompt, _ = planned(season_state(OTHER_CHARACTER), first=moment("good"))
    assert LOOK_BACK not in prompt and "How your last posts were" not in prompt


def test_a_third_funny_moment_is_asked_again_once_with_only_what_repeats() -> None:
    calls, prompt, prompts = planned(
        after("funny", "proud", "funny"), first=moment("funny", "success")
    )
    assert calls == 2
    assert "3 of your last 5 posts a funny moment" in prompt
    assert "3 of your last 5" not in prompts[0]


def test_a_different_kind_costs_no_second_plan() -> None:
    calls, *_ = planned(after("funny", "proud", "funny"), first=moment("boring"))
    assert calls == 1


def test_a_nudge_still_decides_the_event_of_its_post() -> None:
    calls, prompt, _ = planned(
        after("funny", "proud", "funny"),
        "get a parrot",
        first=moment("funny", people=("Marta",)),
    )
    assert calls == 1 and "get a parrot" in prompt


# --- A week at a time it looks at its life ---


def test_a_week_after_the_last_look_it_is_due() -> None:
    state = season_state(OTHER_CHARACTER)
    assert not life_review_due(state, DAY)  # never looked: it starts counting
    looked = state.model_copy(update={"life_review_on": DAY})
    assert not life_review_due(looked, DAY + timedelta(days=LIFE_REVIEW_DAYS - 1))
    assert life_review_due(looked, DAY + timedelta(days=LIFE_REVIEW_DAYS))


def test_its_answers_become_threads_it_may_close_old_ones_and_the_story_holds_three() -> (
    None
):
    state = season_state(OTHER_CHARACTER).model_copy(
        update={
            "side_threads": (
                Thread(title="The leaky tap"),
                Thread(title="The neighbour's dog"),
            )
        }
    )
    review = LifeReview(
        missing="friends",
        to_try="pottery",
        new_threads=(Thread(title="Pottery class"), Thread(title="Old friend Rui")),
        close=("the leaky tap",),
    )
    made = apply_life_review(state, review, DAY)
    assert [t.title for t in made.side_threads] == [
        "The neighbour's dog",
        "Pottery class",
        "Old friend Rui",
    ]
    assert made.life_review_on == DAY


def test_the_story_update_does_the_weekly_look_once_and_the_first_day_only_counts() -> (
    None
):
    fakes = setup(
        OTHER_CHARACTER,
        StoryUpdate(outline=(OutlineItem(idea="next"),)),
        LifeReview(
            missing="friends",
            unseen="Rui",
            to_try="pottery",
            new_threads=(Thread(title="Pottery class"),),
        ),
    )
    store = InMemoryStoryStore(clock=lambda: NOW)
    fakes.deps = replace(fakes.deps, story=store)
    acts = ReflectionActivities(fakes.deps)
    pid = OTHER_CHARACTER.core.id

    asyncio.run(acts.update_story(UpdateStoryInput(persona=OTHER_CHARACTER, at=NOW)))
    assert fakes.llm.count(LifeReview) == 0
    version = asyncio.run(store.story_state(pid))
    assert version is not None and version.state.life_review_on == NOW.date()

    week = NOW + timedelta(days=LIFE_REVIEW_DAYS)
    asyncio.run(acts.update_story(UpdateStoryInput(persona=OTHER_CHARACTER, at=week)))
    [prompt] = fakes.llm.prompts(LifeReview)
    assert LIFE_LINE in prompt and "outside your work" in prompt
    version = asyncio.run(store.story_state(pid))
    assert version is not None
    assert "Pottery class" in [t.title for t in version.state.side_threads]
    assert version.state.life_review_on == week.date()

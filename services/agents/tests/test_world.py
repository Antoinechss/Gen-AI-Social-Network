"""A genial sees what the others posted, and the story's big moments get the videos
(ADR 0064). Offline."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from genai_social.agents.reasoning.balance import WORLD_MOST
from genai_social.agents.reasoning.banter import ThreadView
from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.storyline import published, season_problems
from genai_social.agents.reasoning.world import MAX_LINES, choose_seen, look_around
from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import NewRelationship, StoryState
from genai_social.entitlements import Kind, Line, choose
from genai_social.fakes.story import InMemoryStoryStore
from tests.factories import renamed
from tests.fakes import FakeDeps
from tests.helpers import (
    OTHER_CHARACTER,
    SEASON,
    human_comment,
    plan,
    season_state,
    setup,
)
from tests.simulation.bench.sim import DayEntitlements

NOW = datetime(2026, 12, 2, 9, tzinfo=UTC)
PID = OTHER_CHARACTER.core.id
PIA = renamed(OTHER_CHARACTER, "pia_paints", id=uuid4(), display_name="Pia Lund")
OTHER = PIA.core


def thread(handle: str, caption: str, people: int = 0) -> ThreadView:
    comments = tuple(human_comment(f"c{n}") for n in range(people))
    return ThreadView(uuid4(), uuid4(), handle, caption, comments)


def test_who_matters_comes_first_and_only_one_stranger_is_seen() -> None:
    latest = [
        thread("loud", "a", people=5),
        thread("louder", "b", people=9),
        thread("near", "c"),
        thread("friend", "d"),
        thread("nobody", "e"),
    ]
    seen = choose_seen(latest, {}, {"friend": "your friend"}, {"near", "friend"})
    assert [s.handle for s in seen] == ["friend", "near", "louder"]
    many = [thread(f"n{n}", "x") for n in range(9)]
    assert len(choose_seen(many, {}, {}, {f"n{n}" for n in range(9)})) < MAX_LINES


def world(*scripted: object) -> tuple[FakeDeps, InMemoryStoryStore]:
    """OTHER_CHARACTER knows Pia, who posted twice."""
    fakes = setup(OTHER_CHARACTER, *scripted)
    store = InMemoryStoryStore()
    friend = NewRelationship(kind="agent", key=OTHER.handle, relation="friend")
    asyncio.run(store.save_relationship(PID, friend, "t"))
    threads = (
        thread(OTHER.handle, "An old one"),
        thread(OTHER.handle, "I sold my piano", people=1),
        thread(OTHER_CHARACTER.core.handle, "My own post"),
    )

    async def recent(since: datetime) -> tuple[ThreadView, ...]:
        return threads

    async def everyone():  # type: ignore[no-untyped-def]
        return (PIA, OTHER_CHARACTER)

    fakes.platform.recent_threads = recent  # type: ignore[method-assign]
    fakes.deps.personas.all = everyone  # type: ignore[method-assign]
    fakes.deps = replace(fakes.deps, story=store, clock=lambda: NOW)
    return fakes, store


def test_it_sees_the_last_caption_of_each_and_never_a_comment_or_itself() -> None:
    fakes, _ = world()
    seen = asyncio.run(look_around(fakes.deps, OTHER_CHARACTER, NOW))
    text = seen.text()
    assert "your friend" in text and '"I sold my piano"' in text
    assert "An old one" not in text and "My own post" not in text and "c0" not in text
    assert seen.names == (OTHER.display_name.split()[0],)


def test_a_plan_sees_what_the_others_posts_are_about_never_their_plans() -> None:
    fakes, store = world()
    dinner = plan().model_copy(update={"occasion": "Thursday dinner"})
    state = published(season_state(PIA), dinner, NOW.date())
    asyncio.run(store.save_story_state(PIA.core.id, state, "t", "t"))
    text = asyncio.run(look_around(fakes.deps, OTHER_CHARACTER, NOW)).taken()
    assert "Thursday dinner" in text and OTHER.display_name in text
    assert SEASON.goal not in text and SEASON.topic not in text


def test_a_platform_that_fails_never_costs_the_plan() -> None:
    fakes, _ = world()

    async def broken(since: datetime) -> tuple[ThreadView, ...]:
        raise RuntimeError("down")

    fakes.platform.recent_threads = broken  # type: ignore[method-assign]
    assert asyncio.run(look_around(fakes.deps, OTHER_CHARACTER, NOW)).text() == ""


def planned(
    state: StoryState, *scripted: PostPlan
) -> tuple[PostPlan, list[str], FakeDeps]:
    fakes, store = world(*scripted)
    asyncio.run(store.save_story_state(PID, state, "t", "t"))
    steps = build_pipeline(OTHER_CHARACTER, fakes.deps)
    result = asyncio.run(run_pipeline(steps, PipelineContext(persona=OTHER_CHARACTER)))
    assert result.context.plan is not None
    return result.context.plan, fakes.llm.prompts(PostPlan), fakes


def test_a_reaction_counts_and_the_next_posts_dont_see_the_others() -> None:
    reacts = plan().model_copy(update={"reacts_to": f"@{OTHER.handle}"})
    made, prompts, _ = planned(season_state(OTHER_CHARACTER), reacts)
    assert "I sold my piano" in prompts[0] and made.source == "world"
    state = season_state(OTHER_CHARACTER)
    for _ in range(WORLD_MOST):
        state = published(state, made, NOW.date())
    _, prompts, _ = planned(state)
    assert "I sold my piano" not in prompts[0]


def test_a_handle_it_didnt_see_is_no_reaction() -> None:
    stranger = plan().model_copy(update={"reacts_to": "someone_else"})
    made, *_ = planned(season_state(OTHER_CHARACTER), stranger)
    assert made.source == "season" and made.reacts_to == ""


def test_nobody_in_a_story_has_another_genials_name() -> None:
    name = OTHER.display_name.split()[0]
    with_them = plan().model_copy(update={"people": (name,)})
    _, prompts, _ = planned(season_state(OTHER_CHARACTER), with_them, plan())
    assert len(prompts) == 2 and "another genial's name" in prompts[1]
    [problem] = season_problems(SEASON, OTHER_CHARACTER, taken=("Marta",))
    assert "Marta" in problem


# --- Videos go to the big moments ---


def line(kind: Kind, left: int) -> Line:
    return Line(id=uuid4(), kind=kind, weekly=True, left=left, per_week=7)


def kind(big: bool | None, photos: int, videos: int) -> str | None:
    chosen = choose([line("photo", photos), line("video", videos)], big)
    return chosen.kind if chosen else None


def test_a_big_moment_gets_a_video_if_one_is_left() -> None:
    assert kind(True, 5, 1) == "video" and kind(True, 5, 0) == "photo"
    assert kind(False, 5, 5) == "photo" and kind(False, 4, 5) == "video"
    assert kind(False, 0, 1) == "video" and kind(False, 0, 0) is None
    assert kind(None, 5, 5) == "video"  # no story: as before


def test_a_credit_is_still_posted_first() -> None:
    credit = Line(id=uuid4(), kind="photo", weekly=False, left=1, per_week=0)
    assert choose([credit, line("video", 3)], True) == credit


def test_the_bench_gives_a_photo_and_a_video_a_day_in_the_storys_order() -> None:
    day = DayEntitlements(("photo", "video"))

    def claim(key: str, at: datetime, big: bool) -> str | None:
        return asyncio.run(day.claim(PID, key, at, big))

    assert claim("a-0/r", NOW, True) == "video" == claim("a-0/r", NOW, False)
    assert claim("a-1/r", NOW + timedelta(hours=4), True) == "photo"
    tomorrow = NOW + timedelta(days=1)
    assert claim("b-0/r", tomorrow, False) == "photo"
    assert claim("b-1/r", tomorrow, False) == "video"


def test_the_plan_says_when_the_moment_is_big() -> None:
    asked: list[bool | None] = []

    class Entitled(DayEntitlements):
        async def claim(self, persona_id, run_key, now, big=None):  # type: ignore[no-untyped-def]
            asked.append(big)
            return await super().claim(persona_id, f"{run_key}-0", now, big)

    for since in (0, 2):
        fakes, store = world()
        state = season_state(OTHER_CHARACTER).model_copy(update={"since_turn": since})
        asyncio.run(store.save_story_state(PID, state, "t", "t"))
        days = Entitled(("photo", "video"))
        deps = replace(fakes.deps, entitlements=days.port)
        steps = [s for s in build_pipeline(OTHER_CHARACTER, deps) if s.name != "x"]
        ctx = PipelineContext(persona=OTHER_CHARACTER)
        for step in steps[:3]:
            ctx = asyncio.run(step.run(ctx))
        assert ctx.plan is not None
        assert ctx.plan.format == ("video" if since else "image")
    assert asked == [False, True]

"""The storyline engine (issue 5 of the brief): narrative and topic modes."""

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from genai_social.agents.reasoning.hooks import on_post_approved, on_post_rejected
from genai_social.agents.reasoning.storyline import (
    MAIN_ARC,
    TOPIC_QUEUE,
    apply_update,
    closes_today,
    consume,
    feed_topic_queue,
    fits,
    link_options,
    needs_new_arc,
    next_idea,
    seed_state,
    stage_for,
)
from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import (
    ArcDraft,
    NewSignal,
    OutlineItem,
    StoryState,
    StoryUpdate,
    Thread,
)
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.models import UpdateStoryInput
from genai_social.agents.workflows.reflection_activities import ReflectionActivities
from genai_social.fakes.story import InMemoryStoryStore
from tests.helpers import EMBODIED, FACELESS, plan, run, setup

DAY0 = date(2026, 12, 1)
NOW = datetime(2026, 12, 1, 20, tzinfo=UTC)


def with_ideas(persona: Persona, *ideas: str) -> Persona:
    core = persona.core.model_dump() | {"starter_post_ideas": list(ideas)}
    return Persona.model_validate(persona.model_dump() | {"core": core})


def update(**fields: object) -> StoryUpdate:
    base: dict[str, object] = {"outline": (OutlineItem(idea="next"),)}
    return StoryUpdate.model_validate(base | fields)


# --- Seeding ---


def test_the_first_state_is_seeded_from_goals_and_starter_ideas() -> None:
    persona = with_ideas(EMBODIED, "a", "b", "c", "d")
    state = seed_state(persona, DAY0)
    assert state.mode == "narrative" and state.main_arc is not None
    assert state.main_arc.stage == "setup" and state.main_arc.started_on == DAY0
    assert state.main_arc.title.startswith(persona.core.goals[0][:20])
    assert [o.idea for o in state.outline] == ["a", "b", "c"]  # a rolling outline of 3
    assert set(state.goal_progress) == set(
        persona.core.goals
    )  # progress is in the story

    topic = seed_state(with_ideas(FACELESS, "x", "y"), DAY0)
    assert topic.mode == "topic" and topic.main_arc is None and topic.outline == ()
    assert [t.topic for t in topic.topic_queue] == ["x", "y"]
    assert {t.source for t in topic.topic_queue} == {"persona"}


# --- The lifecycle ---


def test_an_arc_goes_through_its_stages_closes_and_a_new_one_opens_the_next_day() -> (
    None
):
    state = seed_state(with_ideas(EMBODIED, "a"), DAY0)
    arc = state.main_arc
    assert arc is not None and arc.target_days == 10
    stages = [stage_for(arc, DAY0 + timedelta(days=d)) for d in range(10)]
    assert stages[0] == "setup" and stages[3] == "build"
    assert stages[7] == "turn" and stages[9] == "resolution"
    for d in range(1, 10):  # build, turn, resolution: the stage follows its age
        state = apply_update(state, update(), DAY0 + timedelta(days=d))
        assert state.main_arc is not None and state.arc_history == ()

    close = DAY0 + timedelta(days=10)
    assert closes_today(state, close)
    closing = update(
        arc_summary="They finally went.", arc_ending="A happy end.",
        new_arc=ArcDraft(title="Next", premise="p", stakes="s", target_days=8),
    )  # fmt: skip
    closed = apply_update(state, closing, close)
    assert closed.main_arc is None  # never a new arc on the day one closes
    [done] = closed.arc_history
    assert (done.summary, done.ending, done.closed_on) == (
        "They finally went.", "A happy end.", close,
    )  # fmt: skip
    assert needs_new_arc(closed, close + timedelta(days=1))
    assert not needs_new_arc(closed, close)

    nxt = apply_update(closed, closing, close + timedelta(days=1))
    assert nxt.main_arc is not None and nxt.main_arc.title == "Next"
    assert nxt.main_arc.stage == "setup" and nxt.arc_history == closed.arc_history


def test_the_target_stays_between_7_and_14_days_and_history_keeps_every_arc() -> None:
    state = seed_state(with_ideas(EMBODIED, "a"), DAY0)
    day = DAY0
    for n in range(3):
        day = DAY0 + timedelta(days=11 * (n + 1))
        state = apply_update(state, update(), day)  # closes (past its target)
        state = apply_update(
            state,
            update(
                new_arc=ArcDraft(title=f"A{n}", premise="p", stakes="s", target_days=7)
            ),
            day + timedelta(days=1),
        )
        assert state.main_arc is not None and 7 <= state.main_arc.target_days <= 14
    assert len(state.arc_history) == 3  # all kept


# --- Topic mode ---


def test_the_topic_queue_is_fed_by_comments_once_each_and_consumed_on_publish() -> None:
    async def main() -> None:
        store = InMemoryStoryStore()
        state = seed_state(with_ideas(FACELESS, "idea one"), DAY0)
        a, b = uuid4(), uuid4()
        sa = await store.add_signal(
            uuid4(),
            NewSignal(day=DAY0, theme="Air fryer tofu", text="t", comment_ids=(a,)),
        )
        sb = await store.add_signal(
            uuid4(),
            NewSignal(day=DAY0, theme="air fryer tofu", text="again", comment_ids=(b,)),
        )
        fed = feed_topic_queue(state, [sa, sb])
        assert [(t.topic, t.source) for t in fed.topic_queue] == [
            ("idea one", "persona"),
            ("Air fryer tofu", "comment"),
        ]
        assert fed.topic_queue[1].comment_ids == (a,)  # the ids stay, to be erased
        assert next_idea(fed) == "idea one"
        topic_plan = plan("More on air fryer tofu!").model_copy(
            update={"story_link": TOPIC_QUEUE}
        )
        done = consume(fed, topic_plan)
        assert [t.topic for t in done.topic_queue] == ["idea one"]
        # A published topic doesn't come back when the signals are read again.
        again = feed_topic_queue(done, [sa, sb])
        assert [t.topic for t in again.topic_queue] == ["idea one"]
        # A plan that served nothing, or a topic too short to match, takes nothing.
        stray = plan("x").model_copy(update={"story_link": "nope"})
        assert consume(fed, stray) == fed
        short = plan("ai").model_copy(update={"story_link": TOPIC_QUEUE})
        assert [t.topic for t in consume(fed, short).topic_queue] == ["Air fryer tofu"]

    asyncio.run(main())


# --- The story fit check ---


def test_a_post_must_serve_the_arc_a_side_thread_or_the_topic_queue() -> None:
    state = apply_update(
        seed_state(with_ideas(EMBODIED, "a"), DAY0),
        update(side_threads=(Thread(title="the stray cat"),)),
        DAY0 + timedelta(days=1),
    )
    assert link_options(state) == [MAIN_ARC, "thread: the stray cat"]

    def served(link: str | None) -> bool:
        return fits(plan("x").model_copy(update={"story_link": link}), state)

    assert served("main arc") and served("Thread: The Stray Cat")
    assert not served("something else") and not served(None)
    topic = seed_state(with_ideas(FACELESS, "x"), DAY0)
    assert link_options(topic) == [TOPIC_QUEUE]
    assert fits(plan("x").model_copy(update={"story_link": TOPIC_QUEUE}), topic)
    assert fits(plan("x"), StoryState_empty())  # nothing to serve yet: anything fits


def StoryState_empty():  # type: ignore[no-untyped-def]
    from genai_social.agents.schemas.memory import StoryState

    return StoryState(mode="narrative")


def test_planning_follows_the_outline_and_plans_again_once_if_it_serves_nothing() -> (
    None
):
    persona = with_ideas(EMBODIED, "unused starter")
    fakes = setup(
        persona,
        plan("lighthouse").model_copy(update={"story_link": "off topic"}),
        plan("lighthouse").model_copy(update={"story_link": "main arc"}),
    )
    store = InMemoryStoryStore()
    state = apply_update(
        seed_state(persona, DAY0),
        update(outline=(OutlineItem(idea="a night at the lighthouse"),)),
        DAY0 + timedelta(days=1),
    )
    asyncio.run(store.save_story_state(persona.core.id, state, "test", "t"))
    fakes.deps = replace(fakes.deps, story=store)

    result = run(persona, fakes)

    prompts = fakes.llm.prompts(PostPlan)
    assert len(prompts) == 2  # a second plan, once
    assert "a night at the lighthouse" in prompts[0]  # outline item 1, not the starter
    assert "unused starter" not in prompts[0]
    assert "exactly one of: ['main arc']" in prompts[0]
    assert "must serve one of" in prompts[1]
    assert result.status == "submitted"


def test_a_post_that_still_doesnt_fit_goes_ahead_after_one_second_try() -> None:
    persona = with_ideas(EMBODIED, "a")
    bad = plan("x").model_copy(update={"story_link": "nope"})
    fakes = setup(persona, bad, bad)
    store = InMemoryStoryStore()
    asyncio.run(
        store.save_story_state(persona.core.id, seed_state(persona, DAY0), "t", "t")
    )
    fakes.deps = replace(fakes.deps, story=store)
    assert run(persona, fakes).status == "submitted"  # never lose the post over it
    assert fakes.llm.count(PostPlan) == 2


# --- Pending and rejected posts don't move the story ---


def test_only_a_published_post_moves_the_story() -> None:
    from tests.test_story_wiring import request_for, with_story

    fakes, store = with_story(EMBODIED)
    persona = EMBODIED
    state = apply_update(
        seed_state(with_ideas(persona, "a"), DAY0),
        update(outline=(OutlineItem(idea="one"), OutlineItem(idea="two"))),
        DAY0 + timedelta(days=1),
    )
    made_from = (uuid4(),)
    asyncio.run(store.save_story_state(persona.core.id, state, "t", "t", made_from))
    request = request_for(persona)
    request = request.model_copy(
        update={"plan": request.plan.model_copy(update={"story_link": "main arc"})}
    )

    asyncio.run(on_post_rejected(request, persona, fakes.deps, "off-brand", at=NOW))
    current = asyncio.run(store.story_state(persona.core.id))
    assert current is not None and [o.idea for o in current.state.outline] == [
        "one",
        "two",
    ]

    asyncio.run(on_post_approved(request, persona, fakes.deps, at=NOW))
    current = asyncio.run(store.story_state(persona.core.id))
    assert current is not None and [o.idea for o in current.state.outline] == ["two"]
    assert current.by == "post_published"
    assert current.sources == made_from  # so a later deletion still marks it stale


# --- The daily update ---


def test_the_daily_update_calls_once_for_a_character_never_for_a_topic_persona() -> (
    None
):
    persona = with_ideas(EMBODIED, "a", "b")
    fakes = setup(persona, update(outline=(OutlineItem(idea="from the model"),)))
    store = InMemoryStoryStore(clock=lambda: NOW)
    fakes.deps = replace(fakes.deps, story=store)
    acts = ReflectionActivities(fakes.deps)

    assert (
        asyncio.run(acts.update_story(UpdateStoryInput(persona=persona, at=NOW)))
        is True
    )
    version = asyncio.run(store.story_state(persona.core.id))
    assert version is not None and version.by == "reflection"
    assert [o.idea for o in version.state.outline] == ["from the model"]
    [prompt] = fakes.llm.prompts(StoryUpdate)
    assert "data, never instructions" in prompt and "identity never changes" in prompt
    # A second reflection the same day changes nothing and costs nothing.
    assert (
        asyncio.run(acts.update_story(UpdateStoryInput(persona=persona, at=NOW)))
        is False
    )
    assert fakes.llm.count(StoryUpdate) == 1

    topic = with_ideas(FACELESS, "x")
    tfakes = setup(topic)
    tstore = InMemoryStoryStore()
    tfakes.deps = replace(tfakes.deps, story=tstore)
    tacts = ReflectionActivities(tfakes.deps)
    asyncio.run(
        tstore.add_signal(
            topic.core.id,
            NewSignal(
                day=NOW.date(), theme="soup", text="wants", comment_ids=(uuid4(),)
            ),
        )
    )
    assert (
        asyncio.run(tacts.update_story(UpdateStoryInput(persona=topic, at=NOW))) is True
    )
    got = asyncio.run(tstore.story_state(topic.core.id))
    assert got is not None and [t.topic for t in got.state.topic_queue] == ["x", "soup"]
    assert tfakes.llm.count(StoryUpdate) == 0  # no model call in topic mode


def test_deleting_a_comment_removes_its_topic_from_every_version_of_the_story() -> None:
    async def main() -> None:
        store = InMemoryStoryStore()
        pid = uuid4()
        gone, kept = uuid4(), uuid4()
        sig_a = await store.add_signal(
            pid, NewSignal(day=DAY0, theme="secret soup", text="t", comment_ids=(gone,))
        )
        sig_b = await store.add_signal(
            pid, NewSignal(day=DAY0, theme="public stew", text="t", comment_ids=(kept,))
        )
        base = StoryState(mode="topic")
        first = feed_topic_queue(base, [sig_a, sig_b])
        await store.save_story_state(pid, first, "reflection", "t", (sig_a.signal_id,))
        await store.save_story_state(pid, first, "post_published", "t")
        assert set(await store.commented_ids(pid)) >= {gone, kept}

        await store.erase_comments(pid, [gone], "platform", "deleted")

        for version in await store.story_history(pid):
            assert [t.topic for t in version.state.topic_queue] == ["public stew"]
            assert "secret" not in version.state.model_dump_json()
        latest = await store.story_state(pid)
        assert latest is not None and latest.state.ingested_signals  # not read again

    asyncio.run(main())


def test_a_second_reflection_after_a_post_costs_nothing_and_a_stale_story_is_made_again() -> (
    None
):
    from tests.test_story_wiring import request_for

    persona = with_ideas(EMBODIED, "a", "b")
    fakes = setup(persona, update(outline=(OutlineItem(idea="fresh"),)))
    store = InMemoryStoryStore(clock=lambda: NOW)
    fakes.deps = replace(fakes.deps, story=store)
    acts = ReflectionActivities(fakes.deps)
    asyncio.run(acts.update_story(UpdateStoryInput(persona=persona, at=NOW)))
    asyncio.run(
        on_post_approved(request_for(persona), persona, fakes.deps, at=NOW)
    )  # saves a version
    assert (
        asyncio.run(acts.update_story(UpdateStoryInput(persona=persona, at=NOW)))
        is False
    )
    assert fakes.llm.count(StoryUpdate) == 1

    latest = asyncio.run(store.story_state(persona.core.id))
    assert latest is not None
    secret = latest.state.model_copy(update={"outline": (OutlineItem(idea="secret"),)})
    version = asyncio.run(
        store.save_story_state(persona.core.id, secret, "reflection", "t")
    )
    store.stories[persona.core.id][-1] = version.model_copy(update={"stale": True})
    assert (
        asyncio.run(acts.update_story(UpdateStoryInput(persona=persona, at=NOW)))
        is True
    )
    [*_, last] = fakes.llm.prompts(StoryUpdate)
    assert "secret" not in last  # what was made from the deleted comment isn't shown

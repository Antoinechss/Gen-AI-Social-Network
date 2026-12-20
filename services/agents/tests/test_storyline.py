"""The storyline engine: seasons, turns and episodes (ADR 0063). Offline."""

import asyncio
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.hooks import on_post_approved, on_post_rejected
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.pull import read_ideas, worth
from genai_social.agents.reasoning.season import made_up, own_past
from genai_social.agents.reasoning.storyline import (
    MAIN_ARC,
    MISSING_POSTS,
    QUESTION_WAIT,
    apply_update,
    due_question,
    fits,
    is_sparse,
    link_options,
    merge_cast,
    missing_people,
    needs_season,
    next_idea,
    next_turn,
    not_yet_happened,
    open_season,
    published,
    season_problems,
    seed_state,
    stage_of,
    story_view,
    turn_due,
)
from genai_social.agents.schemas.loop import (
    IdeaMark,
    IdeasRead,
    PostPlan,
    SeasonRead,
    SeasonsRead,
)
from genai_social.agents.schemas.memory import (
    Arc,
    CastUpdate,
    OutlineItem,
    SeasonDraft,
    SeasonIdea,
    SeasonIdeas,
    StoryState,
    StoryUpdate,
    Thread,
    TurnDraft,
)
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.models import UpdateStoryInput
from genai_social.agents.workflows.reflection_activities import ReflectionActivities
from genai_social.fakes.story import InMemoryStoryStore
from tests.helpers import EMBODIED, SEASON, plan, season_state, setup

DAY0 = date(2026, 12, 1)
NOW = datetime(2026, 12, 1, 20, tzinfo=UTC)
PID = EMBODIED.core.id


def with_ideas(persona: Persona, *ideas: str) -> Persona:
    core = persona.core.model_dump() | {"starter_post_ideas": list(ideas)}
    return Persona.model_validate(persona.model_dump() | {"core": core})


def update(**fields: object) -> StoryUpdate:
    base: dict[str, object] = {"outline": (OutlineItem(idea="next"),)}
    return StoryUpdate.model_validate(base | fields)


def post(**fields: object) -> PostPlan:
    return plan("x").model_copy(update={"open_question": ""} | fields)


def after(state: StoryState, *posts: PostPlan) -> StoryState:
    for one in posts:
        state = published(state, one, DAY0)
    return state


# --- The first season ---


def test_before_the_first_season_there_are_only_the_first_ideas() -> None:
    state = seed_state(with_ideas(EMBODIED, "a", "b", "c", "d"))
    assert state.main_arc is None and needs_season(state)
    assert [o.idea for o in state.outline] == ["a", "b", "c"]


def test_an_arc_from_before_seasons_is_replaced() -> None:
    arc = Arc(title="t", premise="p", stakes="s", stage="build", started_on=DAY0)
    assert needs_season(StoryState(main_arc=arc))
    assert not needs_season(season_state(EMBODIED))


def test_data_from_before_seasons_still_loads() -> None:
    old = {"topic_queue": [{"topic": "x"}], "follow_ups": [], "since_main": 2}
    assert StoryState.model_validate(old) == StoryState()


def test_a_season_that_repeats_the_character_file_or_one_tone_is_refused() -> None:
    assert season_problems(SEASON, EMBODIED) == []

    def problem(**fields: object) -> str:
        return " ".join(season_problems(SEASON.model_copy(update=fields), EMBODIED))

    assert "background" in problem(goal=EMBODIED.core.goals[0])
    assert "stakes are vague" in problem(stakes="Whether it works out.")
    fights = tuple(TurnDraft(what=f"fight {n}", event="conflict") for n in range(3))
    assert "two turns in a row" in problem(turns=fights)
    quiet = (*SEASON.turns[:2], TurnDraft(what="a nap", event="quiet"))
    assert "quiet" in problem(turns=quiet)
    same = tuple(
        t.model_copy(update={"what": f"{t.what} The empty flat again."})
        for t in SEASON.turns
    )
    assert "turns are about 'empty flat'" in problem(turns=same)


def test_the_first_post_is_planned_from_a_season_that_is_written_once() -> None:
    fakes = setup(EMBODIED)
    store = InMemoryStoryStore()
    fakes.deps = replace(fakes.deps, story=store)
    made = run_post(fakes)
    run_post(fakes)
    assert fakes.llm.count(SeasonDraft) == 3 and fakes.llm.tiers(SeasonDraft) == {
        "frontier"
    }
    prompt = fakes.llm.prompts(PostPlan)[0]
    assert SEASON.episodes[0] in prompt and SEASON.turns[0].what in prompt
    assert SEASON.turns[1].what not in prompt  # only the next turn is known
    assert made.story_link == MAIN_ARC and made.source == "season"
    people = asyncio.run(store.side_characters(PID))
    assert {p.key for p in people} == {"Marta", "Rui"}
    assert all("flaw" in (p.personality or "") for p in people)


def reads(*seasons: SeasonRead) -> SeasonsRead:
    return SeasonsRead(
        seasons=tuple(
            r.model_copy(update={"number": n}) for n, r in enumerate(seasons, start=1)
        )
    )


def tries(*changes: Mapping[str, object]) -> list[SeasonDraft]:
    return [
        SEASON.model_copy(update={"title": f"Try {n}", **c})
        for n, c in enumerate(changes, start=1)
    ]


def season_kept(fakes) -> tuple[str | None, list[str]]:  # type: ignore[no-untyped-def]
    """The title of the season the genial kept, and the trace of the pick."""
    store = InMemoryStoryStore()
    fakes.deps = replace(fakes.deps, story=store)
    run_post(fakes)
    version = asyncio.run(store.story_state(PID))
    arc = version.state.main_arc if version else None
    said = [d.reasoning or "" for d in store.trace if d.step == "season_pick"]
    return arc.title if arc else None, said


def test_three_seasons_are_written_and_the_boldest_that_fits_is_kept() -> None:
    marks = reads(
        SeasonRead(score=3, bold=3, size=5),
        SeasonRead(score=4, bold=5, size=3),
        SeasonRead(score=5, bold=3, size=4),
    )
    fakes = setup(EMBODIED, *tries({}, {}, {}), marks)
    title, [said] = season_kept(fakes)
    assert title == "Try 2" and fakes.llm.count(SeasonDraft) == 3
    assert fakes.llm.count(SeasonsRead) == 1  # side by side, in one call
    assert fakes.llm.tiers(SeasonsRead) == {"frontier"}
    assert said.startswith("21: Try 2 (bold 5, own 4, size 3)")
    assert said.index("Try 2") < said.index("Try 3") < said.index("Try 1")


def test_a_season_with_a_family_its_file_doesnt_have_is_out() -> None:
    invented = {"second": "My younger sister calls every week and I lie to her."}
    bold, flat = SeasonRead(score=5, bold=5), SeasonRead(score=3, bold=3)
    friend = SeasonRead(score=5, bold=5, made_up=("Ana, an old friend",))
    fakes = setup(EMBODIED, *tries(invented, {}, {}), reads(bold, flat, friend))
    title, [said] = season_kept(fakes)
    assert title == "Try 2" and fakes.llm.count(SeasonDraft) == 3
    assert "out: My younger sister" in said and "out: Ana, an old friend" in said


def test_the_best_is_mended_if_all_three_invent_a_family() -> None:
    invented = {"stakes": "You lose my brother for good, and the workshop with him."}
    fakes = setup(EMBODIED, *tries(invented, invented, invented), SEASON)
    title, _ = season_kept(fakes)
    prompts = fakes.llm.prompts(SeasonDraft)
    assert title == SEASON.title and len(prompts) == 4
    assert "my brother: your file doesn't say it" in prompts[3]


def test_a_family_that_stays_is_never_kept() -> None:
    invented = {"stakes": "You lose my brother for good, and the workshop with him."}
    fakes = setup(EMBODIED, *tries(*[invented] * 5))
    title, _ = season_kept(fakes)  # the post is planned without a season
    assert title is None and fakes.llm.count(SeasonDraft) == 5


def test_a_relative_the_file_names_is_fine() -> None:
    core = EMBODIED.core.model_copy(update={"bio": "Cooks with a brother in Lisbon."})
    persona = EMBODIED.model_copy(update={"core": core})
    draft = SEASON.model_copy(update={"second": "My brother wants the kitchen."})
    state = seed_state(persona)
    assert made_up(draft, own_past(persona, state)) == ()
    assert made_up(draft, own_past(EMBODIED, state)) == ("My brother",)


def test_the_genial_says_what_it_wants_whatever_its_file_leaves_out() -> None:
    silent = SEASON.model_copy(update={"ambitions": SEASON.ambitions[:1]})
    [problem] = season_problems(silent, EMBODIED)
    assert "no ambition for people and city" in problem
    state = open_season(seed_state(EMBODIED), SEASON, NOW.date())
    assert [t.title for t in state.side_threads] == [
        "Be known on your street.",
        SEASON.second,
    ]


def idea(n: int) -> SeasonIdea:
    return SeasonIdea(story=f"Story number {n}.", moment=f"Moment number {n}.")


def mark(n: int, **over: object) -> IdeaMark:
    marks = {"own": 4, "size": 4, "lasts": 4, "bold": 3, "believable": 4}
    return IdeaMark.model_validate({"number": n, **marks, **over})


def test_the_three_best_ideas_are_written() -> None:
    ideas = SeasonIdeas(
        ambitions=SEASON.ambitions, ideas=tuple(idea(n) for n in (1, 2, 3, 4))
    )
    marks = IdeasRead(
        marks=(mark(1), mark(2, bold=5, believable=2), mark(3, bold=4), mark(4))
    )
    fakes = setup(EMBODIED, ideas, marks)
    season_kept(fakes)
    prompts = fakes.llm.prompts(SeasonDraft)
    written = [next(n for n in "1234" if f"Story number {n}" in p) for p in prompts]
    assert written == ["3", "1", "4"] and EMBODIED.core.niche in prompts[0]


def test_an_idea_like_another_genials_loses_marks_but_stays_before_a_one_day_one() -> (
    None
):
    ideas = tuple(idea(n) for n in (1, 2, 3))
    read = IdeasRead(
        marks=(mark(1, same_as=(1,)), mark(2, bold=5, lasts=1), mark(3, same_as=(9,)))
    )
    fakes = setup(EMBODIED, read)
    made = asyncio.run(read_ideas(fakes.deps, EMBODIED, ideas, ["Another season."]))
    assert made[3] > made[1] > made[2]


def test_seasons_are_written_without_ideas_if_they_fail() -> None:
    fakes = setup(EMBODIED)
    fakes.llm.errors[SeasonIdeas] = RuntimeError("down")
    title, _ = season_kept(fakes)
    prompts = fakes.llm.prompts(SeasonDraft)
    assert title and not any("The idea to write" in p for p in prompts)


def test_two_genials_never_keep_the_same_situation() -> None:
    alike = SeasonRead(score=5, bold=5, same_as=(1, 7))
    other_story = SeasonRead(score=4, bold=4)
    fakes = setup(EMBODIED, *tries({}, {}, {}), reads(alike, other_story, alike))
    other = EMBODIED.model_copy(
        update={"core": EMBODIED.core.model_copy(update={"id": uuid4()})}
    )

    async def everyone() -> tuple[Persona, ...]:
        return (EMBODIED, other)

    store = InMemoryStoryStore()
    fakes.deps.personas.all = everyone  # type: ignore[method-assign]
    fakes.deps = replace(fakes.deps, story=store)
    asyncio.run(store.save_story_state(other.core.id, season_state(other), "t", "t"))
    run_post(fakes)
    prompts = fakes.llm.prompts(SeasonDraft)
    assert len(prompts) == 3
    assert all(f"{SEASON.topic}: {SEASON.goal}" in p for p in prompts)
    assert f'"{other.core.display_name.split()[0]}"' in prompts[0]  # its name is taken
    mine = asyncio.run(store.story_state(PID))
    assert mine and mine.state.main_arc and mine.state.main_arc.title == "Try 2"


def test_a_season_gives_no_part_to_another_genial_even_one_that_never_posted() -> None:
    core = EMBODIED.core.model_copy(update={"id": uuid4(), "display_name": "Nia Costa"})
    other = EMBODIED.model_copy(update={"core": core})

    async def everyone() -> tuple[Persona, ...]:
        return (EMBODIED, other)

    rival = {"obstacle": "Nia, the other cook, wants the same flat."}
    fakes = setup(EMBODIED, *tries(rival, rival, rival), SEASON)
    fakes.deps.personas.all = everyone  # type: ignore[method-assign]
    title, _ = season_kept(fakes)
    prompts = fakes.llm.prompts(SeasonDraft)
    assert title == SEASON.title and len(prompts) == 4
    assert "Nia is another genial's name" in prompts[3]


def test_a_name_that_stays_never_costs_the_season() -> None:
    core = EMBODIED.core.model_copy(update={"id": uuid4(), "display_name": "Nia Costa"})
    other = EMBODIED.model_copy(update={"core": core})

    async def everyone() -> tuple[Persona, ...]:
        return (EMBODIED, other)

    rival = {"obstacle": "Nia, the other cook, wants the same flat."}
    fakes = setup(EMBODIED, *tries(*[rival] * 5))
    fakes.deps.personas.all = everyone  # type: ignore[method-assign]
    title, _ = season_kept(fakes)  # the plan's own check still keeps the genial out
    assert title == "Try 5" and fakes.llm.count(SeasonDraft) == 5


def test_one_occasion_or_another_genials_story_costs_marks() -> None:
    whole = SeasonRead(score=4, bold=4, size=4)
    weekly = whole.model_copy(update={"occasion": "Thursday", "on_occasion": 4})
    alike = whole.model_copy(update={"same_as": (1,)})
    assert worth(whole) > worth(weekly) > worth(alike, ["Another season."])
    assert worth(alike) == worth(whole)  # a number that is no genial's


def test_a_season_is_kept_if_its_reader_fails() -> None:
    fakes = setup(EMBODIED)
    fakes.llm.errors[SeasonsRead] = RuntimeError("down")
    title, _ = season_kept(fakes)
    assert title and fakes.llm.count(SeasonDraft) == 3


def run_post(fakes, at: datetime = NOW):  # type: ignore[no-untyped-def]
    deps = replace(fakes.deps, clock=lambda: at)
    result = asyncio.run(
        run_pipeline(build_pipeline(EMBODIED, deps), PipelineContext(persona=EMBODIED))
    )
    assert result.status == "submitted" and result.context.plan is not None
    return result.context.plan


# --- Turns ---


def test_a_turn_comes_at_the_latest_every_third_post() -> None:
    state = season_state(EMBODIED)
    assert not turn_due(state) and not turn_due(after(state, post()))
    due = after(state, post(), post())
    assert turn_due(due)
    assert turn_due(state, sparse=True)  # few posts a week: each one is a turn


def test_posts_two_days_apart_are_sparse() -> None:
    assert is_sparse([NOW, NOW - timedelta(days=2), NOW - timedelta(days=5)])
    assert not is_sparse([NOW, NOW - timedelta(hours=5)])
    assert not is_sparse([NOW]) and not is_sparse([])


def test_only_a_played_turn_moves_the_season_and_the_last_one_closes_it() -> None:
    state = season_state(EMBODIED)
    for _ in range(9):  # time and other posts never do
        state = after(state, post())
    assert state.main_arc is not None and state.main_arc.stage == "setup"
    state = after(state, post(plays_turn=True, change="Marta said it aloud."))
    assert state.main_arc is not None and state.main_arc.stage == "build"
    turn = next_turn(state)
    assert turn is not None and turn.what == SEASON.turns[1].what
    assert state.since_turn == 0 and state.outline == ()
    state = after(state, post(plays_turn=True))
    assert state.main_arc is not None and state.main_arc.stage == "turn"
    state = after(state, post(plays_turn=True, change="You got half of it."))
    assert state.main_arc is None and needs_season(state)
    [done] = state.arc_history
    assert "Marta said it aloud." in done.summary
    assert done.ending == "You got half of it."


def test_the_daily_update_can_rewrite_only_the_turns_still_to_come() -> None:
    state = after(season_state(EMBODIED), post(plays_turn=True))
    new = (TurnDraft(what="Rui disappears.", event="surprise"),)
    changed = apply_update(state, update(next_turns=new), DAY0)
    assert changed.main_arc is not None
    first, second = changed.main_arc.turns
    assert first.played_on == DAY0 and second.what == "Rui disappears."
    assert changed.main_arc.stage == stage_of(changed.main_arc.turns) == "turn"
    same = apply_update(state, update(), DAY0)
    assert same.main_arc == state.main_arc


# --- Episodes: open questions, people, ideas ---


def test_an_open_question_gets_its_answer_after_a_few_posts() -> None:
    state = after(season_state(EMBODIED), post(open_question="Who has the keys?"))
    assert due_question(state) is None
    state = after(state, *(post() for _ in range(QUESTION_WAIT)))
    assert due_question(state) == "Who has the keys?"
    state = after(state, post(answers="Who has the keys?"))
    assert state.open_questions == ()


def test_at_most_three_questions_stay_open_and_the_oldest_are_kept() -> None:
    names = ("the ladder", "a missing cat", "red shoes", "that letter", "her cousin")
    state = after(season_state(EMBODIED), *(post(open_question=n) for n in names))
    assert [q.question for q in state.open_questions] == [
        "the ladder",
        "a missing cat",
        "her cousin",
    ]


def test_people_missing_for_a_while_are_noticed_and_leave_only_when_told() -> None:
    state = season_state(EMBODIED)
    seen = after(state, *(post(people=("Marta",)) for _ in range(MISSING_POSTS)))
    assert missing_people(seen) == ["Rui"]
    cast = merge_cast(
        seen.cast,
        (
            CastUpdate(name="Rui", left=True),
            CastUpdate(name="Marta", state="Not speaking to you."),
            CastUpdate(name="Ines", link="a courier"),
        ),
    )
    assert [p.name for p in cast] == ["Marta", "Ines"]
    assert cast[0].flaw == "gossips" and cast[0].state == "Not speaking to you."


def test_the_idea_that_was_posted_leaves_the_outline_and_a_tired_one_is_skipped() -> (
    None
):
    state = season_state(EMBODIED)
    assert next_idea(state) == SEASON.episodes[0]
    assert next_idea(state, ["the stairs"]) == SEASON.episodes[1]
    state = after(state, post(outline_idea=SEASON.episodes[0]))
    assert [o.idea for o in state.outline] == [SEASON.episodes[1]]


def test_the_genial_reads_what_happened_and_the_next_turn_only() -> None:
    state = after(season_state(EMBODIED), post(plays_turn=True, change="She said it."))
    view = story_view(state)
    assert view["season"]["happened"] == ["She said it."]
    assert view["season"]["next_turn_not_happened_yet"] == SEASON.turns[1].what
    assert SEASON.turns[2].what not in str(view) and "posts_since" not in str(view)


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


# --- The Plan step ---


def planned(state: StoryState, *plans: PostPlan) -> tuple[PostPlan, list[str]]:
    fakes = setup(EMBODIED, *plans)
    store = InMemoryStoryStore()
    asyncio.run(store.save_story_state(PID, state, "test", "t"))
    fakes.deps = replace(fakes.deps, story=store)
    return run_post(fakes), fakes.llm.prompts(PostPlan)


def test_a_due_turn_leads_the_post() -> None:
    state = after(season_state(EMBODIED), post(), post(event="win"))
    made, prompts = planned(state)
    assert SEASON.turns[0].what in prompts[0] and "plays the next turn" in prompts[0]
    assert made.plays_turn and made.story_link == MAIN_ARC


def test_between_turns_the_plan_cant_play_one_or_change_the_situation() -> None:
    eager = plan().model_copy(
        update={"plays_turn": True, "situation": "I moved to Oslo."}
    )
    made, prompts = planned(season_state(EMBODIED), eager)
    assert not made.plays_turn and made.situation == ""
    assert "neither tells it" in prompts[0]
    assert made.outline_idea == SEASON.episodes[0]


def test_a_question_followers_waited_for_leads_the_post() -> None:
    state = after(
        season_state(EMBODIED),
        post(open_question="Who has the keys?"),
        post(plays_turn=True),
        post(event="win"),
        post(event="comedy", plays_turn=True),
        post(event="romance"),
    )
    made, prompts = planned(state)
    assert "waited for this long enough" in prompts[0]
    assert made.answers == "Who has the keys?"


def test_a_plan_where_nothing_changes_or_stays_open_is_asked_again_once() -> None:
    flat = plan().model_copy(update={"change": "", "open_question": ""})
    _, prompts = planned(season_state(EMBODIED), flat, flat)
    assert len(prompts) == 2
    assert "doesn't say what changes" in prompts[1]
    assert "nothing concrete stays open" in prompts[1]


def test_a_post_serves_the_season_or_a_side_thread() -> None:
    state = apply_update(
        season_state(EMBODIED),
        update(side_threads=(Thread(title="the stray cat"),)),
        DAY0,
    )
    assert link_options(state) == [MAIN_ARC, "thread: the stray cat"]
    assert fits(plan().model_copy(update={"story_link": "Main Arc"}), state)
    cat = plan().model_copy(update={"story_link": "thread: the stray cat"})
    made, _ = planned(state, cat)
    assert made.source == "thread"
    made, _ = planned(state, plan().model_copy(update={"story_link": "off topic"}))
    assert made.story_link == MAIN_ARC


# --- Pending and rejected posts don't move the story ---


def test_only_a_published_post_moves_the_story() -> None:
    from tests.test_story_wiring import request_for, with_story

    fakes, store = with_story(EMBODIED)
    made_from = (uuid4(),)
    state = season_state(EMBODIED)
    asyncio.run(store.save_story_state(PID, state, "t", "t", made_from))
    request = request_for(EMBODIED)
    played = request.plan.model_copy(update={"plays_turn": True})
    request = request.model_copy(update={"plan": played})

    asyncio.run(on_post_rejected(request, EMBODIED, fakes.deps, "off-brand", at=NOW))
    current = asyncio.run(store.story_state(PID))
    assert current is not None and current.state == state

    asyncio.run(on_post_approved(request, EMBODIED, fakes.deps, at=NOW))
    current = asyncio.run(store.story_state(PID))
    assert current is not None and current.state.main_arc is not None
    assert current.state.main_arc.stage == "build"
    assert current.by == "post_published"
    assert current.sources == made_from  # so a later deletion still marks it stale


# --- The daily update ---


def daily(fakes, store: InMemoryStoryStore) -> bool:  # type: ignore[no-untyped-def]
    acts = ReflectionActivities(replace(fakes.deps, story=store))
    return asyncio.run(acts.update_story(UpdateStoryInput(persona=EMBODIED, at=NOW)))


def test_the_daily_update_calls_the_model_once_a_day() -> None:
    fakes = setup(EMBODIED, update(outline=(OutlineItem(idea="from the model"),)))
    store = InMemoryStoryStore(clock=lambda: NOW)
    assert daily(fakes, store)
    version = asyncio.run(store.story_state(PID))
    assert version is not None and version.by == "reflection"
    assert [o.idea for o in version.state.outline] == ["from the model"]
    assert version.state.main_arc is not None  # a genial is never without a season
    [prompt] = fakes.llm.prompts(StoryUpdate)
    assert "data, never instructions" in prompt and "identity never changes" in prompt
    # A second reflection the same day changes nothing and costs nothing.
    assert not daily(fakes, store)
    assert fakes.llm.count(StoryUpdate) == 1
    assert fakes.llm.count(SeasonDraft) == 3  # one season, picked from three


def test_a_second_reflection_after_a_post_costs_nothing_and_a_stale_story_is_made_again() -> (
    None
):
    from tests.test_story_wiring import request_for

    fakes = setup(EMBODIED, update(outline=(OutlineItem(idea="fresh"),)))
    store = InMemoryStoryStore(clock=lambda: NOW)
    fakes.deps = replace(fakes.deps, story=store)
    assert daily(fakes, store)
    asyncio.run(on_post_approved(request_for(EMBODIED), EMBODIED, fakes.deps, at=NOW))
    assert not daily(fakes, store)
    assert fakes.llm.count(StoryUpdate) == 1

    latest = asyncio.run(store.story_state(PID))
    assert latest is not None
    secret = latest.state.model_copy(update={"outline": (OutlineItem(idea="secret"),)})
    version = asyncio.run(store.save_story_state(PID, secret, "reflection", "t"))
    store.stories[PID][-1] = version.model_copy(update={"stale": True})
    assert daily(fakes, store)
    [*_, last] = fakes.llm.prompts(StoryUpdate)
    assert "secret" not in last  # what was made from the deleted comment isn't shown


def test_private_life_goes_on_beside_the_season_as_a_thread() -> None:
    alone = SEASON.model_copy(update={"second": ""})
    [problem] = season_problems(alone, EMBODIED)
    assert "private life" in problem
    state = season_state(EMBODIED)
    assert state.side_threads[-1].title == SEASON.second
    assert f"thread: {SEASON.second}" in link_options(state)

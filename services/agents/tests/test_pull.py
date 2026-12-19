"""A plan is read as a follower would before it is drafted (ADR 0068). Offline."""

import asyncio
from dataclasses import replace
from datetime import date

from genai_social.agents.reasoning.balance import had_its_share, may_leave, resting
from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.pull import pull_problem, read_plan, stranger_problem
from genai_social.agents.reasoning.reply_checks import (
    knows_them,
    running_words,
    wrong_name,
)
from genai_social.agents.reasoning.steps import instead_order
from genai_social.agents.reasoning.storyline import published
from genai_social.agents.schemas.drafting import PostDraft
from genai_social.agents.schemas.loop import (
    ColdRead,
    ContinuityVerdict,
    Contradiction,
    PlanPull,
    PostPlan,
)
from genai_social.agents.schemas.memory import PostNote, StoryState
from genai_social.fakes.story import InMemoryStoryStore
from tests.helpers import OTHER_CHARACTER, plan, season_state, setup
from tests.test_nudges_in_planning import FakeNudges

WEAK = PlanPull(score=2, missing="Nothing is different after it.")
STRONG = PlanPull(different="Marta has the key.", score=4)


def plans(
    *reads: PlanPull,
    nudge: str = "",
    people: tuple[str, ...] = (),
    state: StoryState | None = None,
) -> list[str]:
    first = plan().model_copy(update={"people": people} if people else {})
    fakes = setup(OTHER_CHARACTER, first, *reads)
    store = InMemoryStoryStore()
    state = state or season_state(OTHER_CHARACTER)
    asyncio.run(store.save_story_state(OTHER_CHARACTER.core.id, state, "t", "t"))
    nudges = FakeNudges(*([nudge] if nudge else []))
    deps = replace(fakes.deps, story=store, nudges=nudges)
    steps = build_pipeline(OTHER_CHARACTER, deps)
    asyncio.run(run_pipeline(steps, PipelineContext(persona=OTHER_CHARACTER)))
    return fakes.llm.prompts(PostPlan)


def test_a_plan_nobody_would_wait_for_is_made_again_once() -> None:
    prompts = plans(WEAK, people=("Marta",))
    assert len(prompts) == 2
    assert "wouldn't wait" in prompts[1] and WEAK.missing in prompts[1]
    assert len(plans(STRONG, people=("Marta",))) == 1


def test_a_reader_that_fails_never_costs_the_post() -> None:
    fakes = setup(OTHER_CHARACTER)
    fakes.llm.errors[PlanPull] = RuntimeError("down")
    fakes.llm.errors[ColdRead] = RuntimeError("down")
    read = asyncio.run(read_plan(fakes.deps, OTHER_CHARACTER, plan()))
    assert read is None and pull_problem(read) is None
    draft = PostDraft(caption="Marta waved.")
    assert asyncio.run(stranger_problem(fakes.deps, OTHER_CHARACTER, draft)) is None


def test_a_nudge_can_be_a_small_moment_beside_the_season() -> None:
    assert len(plans(WEAK, nudge="get a parrot", people=("A stranger",))) == 1
    notes = [PostNote(people=("Marta",), source="season")] * 3
    assert may_leave(notes, ["Marta"])
    nudged = PostNote(people=("Marta",), source="nudge")
    assert not may_leave([*notes, nudged], ["Marta"])  # it was the detour


def test_what_the_reader_names_is_what_is_counted_turns_included() -> None:
    again = PlanPull(about="the lease", different="It is signed.", score=5)
    state = season_state(OTHER_CHARACTER)
    for n in range(3):  # a big moment has one more than the others
        post = plan(f"p{n}").model_copy(update={"about": "lease", "place": f"p{n}"})
        state = published(state, post, date(2026, 12, 2))
    prompts = plans(again, people=("Marta",), state=state)
    assert "plays the next turn" in prompts[0]
    assert len(prompts) == 3 and "'the lease' once more" in prompts[1]
    # The turn waits: the third plan no longer has it, nor a word of why.
    assert "plays the next turn" not in prompts[2]
    assert "waits" in prompts[2] and "the lease" in prompts[2]


def test_what_replaces_a_refused_plan_is_one_detour_at_most() -> None:
    free = instead_order(["the lease"], ["learn to surf"])
    assert "or beside it" in free and "learn to surf" in free
    kept = instead_order(["the lease"], ["learn to surf"], ["Marta"])
    assert "beside" not in kept and "Marta" in kept and "surf" not in kept


def test_a_weekly_dinner_is_one_thing_however_it_is_told() -> None:
    told = [
        PostNote(driver="folded invitations", occasion="Thursday dinner"),
        PostNote(driver="two small tables", occasion="Thursday dinner"),
        PostNote(driver="a pigeon"),
    ]
    assert had_its_share(["enamel bowls", "Thursday dinner"], (), told)
    assert not had_its_share(["enamel bowls"], (), told)
    assert had_its_share(["enamel bowls"], (2, 3), told)  # the reader's own count
    assert "Thursday dinner" in resting(told)


def test_the_seasons_own_goal_is_not_a_repeated_situation() -> None:
    """Iteration 5: Elias's lantern tunnel stopped after three posts, each new event refused
    for being about the tunnel."""
    topic = "lantern tunnel"
    told = [
        PostNote(driver="lantern tunnel power box", occasion="lantern tunnel"),
        PostNote(driver="lantern sketch silk", occasion="lantern tunnel"),
        PostNote(driver="lantern tunnel pitch", occasion="festival pitch"),
    ]
    assert not had_its_share(["test arch in the wind", topic], (), told, topic)
    assert resting(told, topic) == ()
    # The same side of it again still counts.
    again = [*told, PostNote(driver="power box key")]
    assert had_its_share(["the power box", topic], (), again, topic)
    # And the whole story has a limit too.
    assert had_its_share(["test arch", topic], (), [*told, told[0]], topic)


def test_the_cap_says_what_it_refused_and_what_came_instead() -> None:
    state = season_state(OTHER_CHARACTER)
    for n in range(3):
        post = plan(f"p{n}").model_copy(
            update={"occasion": "Thursday dinner", "about": f"a{n}", "place": f"p{n}"}
        )
        state = published(state, post, date(2026, 12, 2))
    fakes = setup(
        OTHER_CHARACTER,
        plan("soup for the dinner"),
        plan("a lost key"),
        PlanPull(about="soup", occasion="Thursday dinner", different="x", score=5),
        PlanPull(about="a key", different="x", score=5),
    )
    store = InMemoryStoryStore()
    asyncio.run(store.save_story_state(OTHER_CHARACTER.core.id, state, "t", "t"))
    steps = build_pipeline(OTHER_CHARACTER, replace(fakes.deps, story=store))
    asyncio.run(run_pipeline(steps, PipelineContext(persona=OTHER_CHARACTER)))
    [said] = [d.reasoning or "" for d in store.trace if d.step == "balance_cap"]
    assert "Thursday dinner ('soup for the dinner')" in said
    assert "replaced by 'a lost key', about 'a key'" in said


def test_people_may_come_back_but_not_the_same_situation() -> None:
    marta = [PostNote(people=("Marta",), driver="Marta") for _ in range(5)]
    assert resting(marta) == ()
    lease = [PostNote(people=("Marta",), driver="the lease") for _ in range(2)]
    assert resting([*marta, *lease]) == ("the lease",)


def test_a_draft_a_stranger_doesnt_get_is_written_again_once() -> None:
    fakes = setup(OTHER_CHARACTER, ColdRead(score=2, lost="Who is Marta?"))
    asyncio.run(
        run_pipeline(
            build_pipeline(OTHER_CHARACTER, fakes.deps),
            PipelineContext(persona=OTHER_CHARACTER),
        )
    )
    first, second = fakes.llm.prompts(PostDraft)
    assert "Who is Marta?" in second and "Who is Marta?" not in first


def test_a_running_joke_is_about_what_the_genial_lived_never_a_claim() -> None:
    said = ["that teapot again", "how is the teapot?", "show us Rocco", "Rocco now"]
    assert running_words(said, "Marta gave me a teapot.") == ["teapot"]


def test_a_habit_that_ends_stops_no_plan() -> None:
    def verdict(kind: str) -> ContinuityVerdict:
        return ContinuityVerdict(
            contradictions=(
                Contradiction.model_validate(
                    {"claim": "c", "conflicts_with": "plays on Thursdays", "kind": kind}
                ),
            )
        )

    assert not verdict("change").blocking and not verdict("habit").blocking
    assert verdict("identity").blocking and verdict("past").blocking


def test_a_reply_shows_it_knows_who_it_answers() -> None:
    before = ["Did the depot call back about the letters?"]
    now = "Any news today?"
    assert knows_them("The depot still hasn't called.", before, now)
    assert not knows_them("Not yet, sorry!", before, now)
    assert knows_them("Thanks!", [], now)  # a first meeting
    assert knows_them("Thanks!", ["wow"], now)  # nothing there to come back to


def test_a_reply_never_calls_someone_by_another_commenters_name() -> None:
    others = ["jules.friend", "marc_daily"]
    assert wrong_name("Ha, Jules, no way", "camille_75", others, "lol") == "jules"
    assert wrong_name("Ha, Camille, no way", "camille_75", others, "lol") is None
    assert wrong_name("Jules is right", "camille_75", others, "ask Jules") is None

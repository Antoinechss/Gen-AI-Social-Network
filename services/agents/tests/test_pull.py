"""A plan is read as a follower would before it is drafted (ADR 0068). Offline."""

import asyncio
from dataclasses import replace

from genai_social.agents.reasoning.balance import always_there
from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.pull import pull_problems
from genai_social.agents.reasoning.reply_checks import knows_them, wrong_name
from genai_social.agents.schemas.loop import (
    ContinuityVerdict,
    Contradiction,
    PlanPull,
    PostPlan,
)
from genai_social.agents.schemas.memory import PostNote
from genai_social.fakes.story import InMemoryStoryStore
from tests.helpers import OTHER_CHARACTER, plan, season_state, setup
from tests.test_nudges_in_planning import FakeNudges

WEAK = PlanPull(score=2, missing="Nothing is different after it.")
STRONG = PlanPull(different="Marta has the key.", score=4)


def plans(*reads: PlanPull, nudge: str = "", people: tuple[str, ...] = ()) -> list[str]:
    first = plan().model_copy(update={"people": people} if people else {})
    fakes = setup(OTHER_CHARACTER, first, *reads)
    store = InMemoryStoryStore()
    state = season_state(OTHER_CHARACTER)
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
    assert asyncio.run(pull_problems(fakes.deps, OTHER_CHARACTER, plan(), ())) == []


def test_a_nudge_reaches_someone_of_the_season() -> None:
    alone = plans(STRONG, nudge="get a parrot", people=("A stranger",))
    assert len(alone) == 2 and "nobody of your season" in alone[1]
    assert len(plans(STRONG, nudge="get a parrot", people=("Marta",))) == 1


def test_who_is_in_every_post_rests_but_one_of_the_season_stays_free() -> None:
    notes = [PostNote(people=("Marta", "Rui")) for _ in range(5)]
    assert always_there(notes, ["Marta", "Rui", "Ines"]) == ("Marta", "Rui")
    assert always_there(notes, ["Marta", "Rui"]) == ("Marta",)
    assert always_there(notes[:3], ["Marta", "Rui"]) == ()
    assert always_there(notes, ["Marta", "Ines"], keep="Marta calls") == ()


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

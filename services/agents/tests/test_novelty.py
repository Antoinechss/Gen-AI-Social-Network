from datetime import date

from genai_social.agents.reasoning.novelty import beat_of, overlap, plan_problems
from genai_social.agents.reasoning.storyline import (
    arc_is_vague,
    drop_published,
    vague_problem,
)
from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import Arc, OutlineItem


def plan(topic: str, hook: str = "x", beat: str = "action") -> PostPlan:
    return PostPlan.model_validate(
        {
            "format": "image",
            "topic": topic,
            "angle": "a",
            "hook": hook,
            "caption_draft": "c",
            "rationale": "r",
            "beat": beat,
        }
    )


def test_same_object_two_posts_in_a_row_is_refused() -> None:
    last = "Packing my red daypack for the night train"
    assert plan_problems(plan("The red daypack zip broke"), [last], [])
    assert not plan_problems(plan("Missed the train, stuck in Lyon"), [last], [])


def test_only_the_last_post_counts_for_the_theme() -> None:
    assert not plan_problems(plan("red daypack"), ["a", "red daypack"][::-1][1:], [])


def test_reflection_at_most_one_in_five() -> None:
    assert plan_problems(plan("new thing", beat="reflection"), [], ["reflection"])
    assert not plan_problems(
        plan("new thing", beat="reflection"), [], ["action"] * 4 + ["reflection"]
    )
    assert not plan_problems(plan("new thing", beat="mishap"), [], ["reflection"])


def test_beat_in_event_text() -> None:
    assert beat_of("Published a post about x: y [beat: mishap]") == "mishap"
    assert beat_of("Published a post about x: y") is None


def test_vague_arcs() -> None:
    assert vague_problem("Marcus goal", "Whether it works out.")
    assert vague_problem("Cinema", "He might lose it.")
    assert (
        vague_problem(
            "The accidental cinema",
            "Marcus owns a cinema he cannot afford and the bank wants answers by Friday.",
        )
        is None
    )
    arc = Arc(
        title="Working towards: x",
        premise="p",
        stakes="Whether it works out.",
        target_days=10,
        stage="setup",
        started_on=date(2026, 12, 1),
    )
    assert arc_is_vague(arc) and not arc_is_vague(None)


def test_published_beats_leave_the_outline_but_never_all_of_it() -> None:
    items = (OutlineItem(idea="Pack the red daypack"), OutlineItem(idea="Meet Tom"))
    kept = drop_published(items, ["Packing the red daypack tonight"])
    assert [i.idea for i in kept] == ["Meet Tom"]
    assert drop_published(items[:1], ["Packing the red daypack tonight"]) == items[:1]
    assert overlap("", "x") == 0.0

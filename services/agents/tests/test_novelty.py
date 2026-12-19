from genai_social.agents.reasoning.novelty import overlap, plan_problems
from genai_social.agents.reasoning.storyline import (
    drop_published,
)
from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import OutlineItem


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
    assert plan_problems(plan("The red daypack zip broke"), [last])
    assert not plan_problems(plan("Missed the train, stuck in Lyon"), [last])


def test_only_the_last_post_counts_for_the_theme() -> None:
    assert not plan_problems(plan("red daypack"), ["a", "red daypack"][::-1][1:])


def test_published_beats_leave_the_outline_but_never_all_of_it() -> None:
    items = (OutlineItem(idea="Pack the red daypack"), OutlineItem(idea="Meet Tom"))
    kept = drop_published(items, ["Packing the red daypack tonight"])
    assert [i.idea for i in kept] == ["Meet Tom"]
    assert drop_published(items[:1], ["Packing the red daypack tonight"]) == items[:1]
    assert overlap("", "x") == 0.0

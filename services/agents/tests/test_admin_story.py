"""Rewriting a story in the admin (admin/agents.py)."""

import json

import pytest

from genai_social.admin.agents import AgentError, AgentLine, Memory, parse_story
from genai_social.db.agent_tables import StoryStateRow

OLD: dict[str, object] = {
    "mode": "narrative",
    "outline": [{"idea": "Packing", "format": "video"}],
    "topic_queue": [],
    "ingested_signals": [],
    "goal_progress": {"mode": "not started"},
}
"""As saved before story and topic modes were removed (#179)."""


def page(state: dict[str, object]) -> Memory:
    return Memory(
        agent=AgentLine("ada", "Ada", "active"),
        core={},
        story=StoryStateRow(state=state),
        versions=(),
        canon=(),
        relationships=(),
        events=(),
        days=(),
        chapters=(),
        signals=(),
        changes=(),
    )


def test_the_box_leaves_retired_fields_out() -> None:
    shown = json.loads(page(OLD).story_json)

    assert set(shown) == {"outline", "goal_progress"}
    assert shown["goal_progress"] == {"mode": "not started"}  # a goal, not the field
    assert parse_story(page(OLD).story_json).outline[0].idea == "Packing"


def test_a_story_with_retired_fields_can_be_saved() -> None:
    assert parse_story(json.dumps(OLD)).outline[0].idea == "Packing"


@pytest.mark.parametrize(
    "story",
    [{"outlien": []}, {"outline": [{"idea": "Packing", "mode": "narrative"}]}],
)
def test_other_unknown_fields_are_still_refused(story: dict[str, object]) -> None:
    with pytest.raises(AgentError, match="no such field"):
        parse_story(json.dumps(OLD | story))

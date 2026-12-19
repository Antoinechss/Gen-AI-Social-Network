"""What a genial knows when it answers comments: its own post and what its story has told,
never what comes next (ADR 0066). Offline."""

import asyncio
from dataclasses import replace
from datetime import date
from uuid import uuid4

from genai_social.agents.reasoning.banter import ThreadView
from genai_social.agents.reasoning.storyline import told_so_far
from genai_social.agents.schemas.engagement import ReplyBatch, ReplyDraft
from genai_social.agents.schemas.memory import StoryState
from genai_social.agents.workflows.engagement_activities import EngagementActivities
from genai_social.agents.workflows.models import DraftPostRepliesInput, PostBatch
from genai_social.fakes.story import InMemoryStoryStore
from tests.helpers import OTHER_CHARACTER, SEASON, human_comment, season_state, setup

CAPTION = "Marta got there first."


def told_once() -> StoryState:
    state = season_state(OTHER_CHARACTER)
    assert state.main_arc is not None
    first, *rest = state.main_arc.turns
    played = first.model_copy(
        update={
            "told": "Marta told the stairs you can't pay.",
            "played_on": date.today(),
        }
    )
    arc = state.main_arc.model_copy(update={"turns": (played, *rest)})
    said = f"{CAPTION}\nShe had the key in her hand."
    return state.model_copy(update={"main_arc": arc, "recent_lines": (said,)})


def test_what_comes_next_is_never_given_away() -> None:
    told = str(told_so_far(told_once()))
    assert "Marta told the stairs" in told and SEASON.goal in told
    assert all(t.what not in told for t in SEASON.turns)
    assert "Rui" not in told  # not in a post yet
    assert "gossips" not in told


def test_a_season_nobody_has_seen_yet_tells_nothing() -> None:
    assert told_so_far(season_state(OTHER_CHARACTER)) == {}


def prompt_for(*, story: bool, posted: bool) -> str:
    comment = human_comment("What did she have in her hand?")
    batch = ReplyBatch(
        replies=(ReplyDraft(comment_id=comment.comment_id, text="A key. The key."),)
    )
    fakes = setup(OTHER_CHARACTER, batch)
    persona_id = OTHER_CHARACTER.core.id
    if posted:
        fakes.platform.threads = [
            ThreadView(comment.post_id, persona_id, "me", CAPTION, (comment,)),
            ThreadView(uuid4(), uuid4(), "someone", "Not mine.", ()),
        ]
    deps = fakes.deps
    if story:
        store = InMemoryStoryStore()
        asyncio.run(store.save_story_state(persona_id, told_once(), "test", "test"))
        deps = replace(deps, story=store)
    request = DraftPostRepliesInput(
        persona=OTHER_CHARACTER,
        batch=PostBatch(post_id=comment.post_id, comments=(comment,), budget=1),
    )
    asyncio.run(EngagementActivities(deps).draft_post_replies(request))
    return fakes.llm.prompts(ReplyBatch)[0]


def test_a_reply_is_written_with_the_post_and_its_story() -> None:
    prompt = prompt_for(story=True, posted=True)
    assert CAPTION in prompt and "She had the key in her hand." in prompt
    assert "Marta told the stairs" in prompt and "Not mine." not in prompt


def test_without_a_story_the_caption_is_enough() -> None:
    prompt = prompt_for(story=False, posted=True)
    assert CAPTION in prompt and "What followers know of your story" not in prompt


def test_a_post_that_is_not_found_changes_nothing() -> None:
    assert "Your post (data)" not in prompt_for(story=True, posted=False)

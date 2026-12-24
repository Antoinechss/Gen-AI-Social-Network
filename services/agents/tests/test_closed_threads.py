"""ADR 0081: a paid-off thread is closed, a person is always recognised, a nudge waits at
most once, moments are bigger, a nudge played again goes another way, and a side
character's name is nobody else's. Offline."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from genai_social.agents.reasoning.brief import (
    landed,
    same_thread,
    without_closed,
    write_brief,
)
from genai_social.agents.reasoning.context import (
    MAX_RETRIES,
    NudgeHint,
    PipelineContext,
)
from genai_social.agents.reasoning.improvise import (
    LIGHT_DAY,
    REGISTER,
    best,
    elsewhere,
    nudge_now,
)
from genai_social.agents.reasoning.names import names_taken
from genai_social.agents.reasoning.own_life import make_note
from genai_social.agents.reasoning.reply_checks import (
    came_back,
    lines_lately,
    people_names,
)
from genai_social.agents.reasoning.steps import Plan
from genai_social.agents.reasoning.storyline import seed_state
from genai_social.agents.schemas.candidates import CandidateMark, CandidatesRead
from genai_social.agents.schemas.engagement import ReplyBatch, ReplyDraft
from genai_social.agents.schemas.loop import Observation, PostMetrics
from genai_social.agents.schemas.memory import (
    Brief,
    BriefThread,
    CastMember,
    NewRelationship,
    PostNote,
)
from genai_social.agents.workflows.engagement_activities import EngagementActivities
from genai_social.agents.workflows.models import DraftPostRepliesInput, PostBatch
from genai_social.fakes.story import InMemoryStoryStore
from tests.helpers import (
    EMBODIED,
    OTHER_CHARACTER,
    human_comment,
    plan,
    reply_record,
    setup,
)

NOW = datetime(2026, 12, 1, 20, tzinfo=UTC)
ENVELOPE = (
    "Priya's sealed envelope, read on the rooftop at 11pm, has not been answered."
)


def test_a_thread_in_other_words_is_the_same_thread_and_a_new_one_is_not() -> None:
    again = "Priya's sealed envelope, read on the rooftop, is still unanswered."
    assert same_thread(again, ENVELOPE)
    assert same_thread(
        "Whether the dinner bet with Odette is settled now that she has finished.",
        "Whether the arm folds the rest of Odette's laundry and wins the dinner.",
    )
    assert not same_thread("Whether Dana keeps her job after the launch.", ENVELOPE)


def test_the_brief_drops_a_thread_its_last_post_landed_however_it_words_it() -> None:
    reworded = BriefThread(
        what="Priya's sealed envelope, read on the rooftop, is still unanswered.",
        posts=8,
    )
    other = BriefThread(what="Whether Dana keeps her job after the launch.", posts=1)
    assert without_closed((reworded, other), (ENVELOPE,)) == (other,)
    assert without_closed((reworded, other), ()) == (reworded, other)


def test_a_post_that_lands_a_thread_says_so_in_its_note() -> None:
    made = plan("the envelope").model_copy(
        update={"pays_off": "Priya asks him in.", "closes": ENVELOPE}
    )
    assert make_note(made).closes == ENVELOPE
    assert make_note(plan("the envelope")).closes == ""


def test_the_brief_after_a_payoff_is_told_it_is_closed_and_never_keeps_it() -> None:
    kept = BriefThread(
        what="Priya's sealed envelope, read on the rooftop, is still unanswered.",
        posts=4,
    )
    written = Brief(
        who="w", deep_want="d", situation="s", threads=(kept,), last_posts=("p",)
    )
    fakes = setup(EMBODIED, written)
    before = Brief(who="w", deep_want="d", situation="s", threads=(kept,))
    state = seed_state(EMBODIED).model_copy(
        update={
            "brief": before,
            "brief_after": 1,
            "told": 2,
            "recent_posts": (PostNote(), PostNote(closes=ENVELOPE)),
        }
    )
    assert landed(state) == (ENVELOPE,)
    made = asyncio.run(write_brief(fakes.deps, EMBODIED, state, ()))
    assert made.brief is not None and made.brief.threads == ()
    [prompt] = fakes.llm.prompts(Brief)
    assert "so they are closed" in prompt and ENVELOPE in prompt


def comment_from(handle: str, text: str, minutes_ago: float = 10):  # type: ignore[no-untyped-def]
    return human_comment(text, minutes_ago=minutes_ago).model_copy(
        update={"author_handle": handle}
    )


def test_recognising_someone_is_never_a_line_said_again() -> None:
    lately = ["Maya Lopez is here!", "Your sourdough starter, again?"]
    names = people_names([comment_from("maya_lopez", "hi")])
    assert came_back("Maya Lopez, hello again.", lately, names=names) is None
    assert came_back("Maya Lopez, hello again.", lately) == "maya lopez"
    said = "my sourdough starter died"
    assert came_back("How is that sourdough starter?", lately, said) is None
    assert came_back("How is that sourdough starter?", lately) == "sourdough starter"
    assert lines_lately(["Hi Maya Lopez", "Maya Lopez again"], names=names) == []


def test_a_regular_is_answered_with_what_they_said_before_even_if_said_lately() -> None:
    earlier = comment_from("hungry_human", "My sourdough starter died.", 60 * 30)
    now = comment_from("hungry_human", "Guess what, I'm back.")
    text = "Welcome back! Did the sourdough starter make it?"
    batch = ReplyBatch(replies=(ReplyDraft(comment_id=now.comment_id, text=text),))
    fakes = setup(OTHER_CHARACTER, batch)
    fakes.llm.script(batch)
    fakes.platform.comments.append(earlier)
    answer = reply_record("Poor sourdough starter!", hours_ago=29)
    fakes.memory.replies.append(
        answer.model_copy(update={"comment_id": earlier.comment_id})
    )
    post = PostBatch(post_id=now.post_id, comments=(now,), budget=1)
    request = DraftPostRepliesInput(persona=OTHER_CHARACTER, batch=post)
    asyncio.run(EngagementActivities(fakes.deps).draft_post_replies(request))
    [prompt] = fakes.llm.prompts(ReplyBatch)  # not drafted again
    assert "never stops you recognising someone" in prompt


def with_nudge(*published: datetime):  # type: ignore[no-untyped-def]
    fakes = setup(EMBODIED)
    deps = replace(fakes.deps, nudge_mode="always")
    nudge = NudgeHint(id=uuid4(), text="Something goes wrong.", at=NOW)
    posts = tuple(
        PostMetrics(
            post_id=uuid4(),
            format="image",
            topic="t",
            published_at=at,
            views=1,
            likes=0,
            comments=0,
            shares=0,
        )
        for at in published
    )
    observed = Observation(
        recent_posts=posts, top_comments=(), trending_topics=(), observed_at=NOW
    )
    ctx = PipelineContext(persona=EMBODIED, observation=observed, retries=MAX_RETRIES)
    return asyncio.run(Plan(deps)._order(ctx, (nudge,))), nudge


def test_a_nudge_waits_one_post_at_most_then_plays_whatever_the_plan() -> None:
    first, _ = with_nudge(NOW - timedelta(hours=3))
    assert first is None  # the last try of the first post after it may do without
    second, nudge = with_nudge(NOW + timedelta(hours=3))
    assert second == nudge


def test_a_nudge_played_again_is_answered_another_way() -> None:
    nudge = NudgeHint(id=uuid4(), text="Something goes wrong.")
    notes = [
        PostNote(nudge="Something goes wrong.", driver="the arm dumps the laundry"),
        PostNote(nudge="Something goes  wrong.", driver="the arm drops the screws"),
        PostNote(nudge="Introduce a friend.", driver="Ruben"),
    ]
    text = nudge_now(nudge, notes)
    assert "the arm dumps the laundry" in text and "the arm drops the screws" in text
    assert "a different kind of thing" in text and "Ruben" not in text
    assert "dropped, spilled or broken" in nudge_now(nudge)


def test_moments_have_stakes_movement_and_places_and_table_bets_come_last() -> None:
    assert "stakes" in REGISTER and "movement" in REGISTER
    assert "can stay light" not in LIGHT_DAY
    read = CandidatesRead(
        marks=(
            CandidateMark(number=1, want_next=5, stranger=5, small=True),
            CandidateMark(number=2, want_next=3, stranger=3),
            CandidateMark(number=3, want_next=2, stranger=2, retells=True),
        )
    )
    kept, line = best(read)
    assert kept == 2 and "1: want 5, stranger 5, small" in line


def test_a_side_character_of_another_genial_lends_nobody_their_name() -> None:
    fakes = setup(EMBODIED)
    store = InMemoryStoryStore(clock=lambda: NOW)
    fakes.personas.personas[OTHER_CHARACTER.core.id] = OTHER_CHARACTER
    odette = NewRelationship(
        kind="side_character", key="Odette Marchal", relation="other"
    )
    asyncio.run(store.save_relationship(OTHER_CHARACTER.core.id, odette, "test"))
    deps = replace(fakes.deps, story=store)
    assert "odette" in asyncio.run(names_taken(deps, EMBODIED))
    mine = seed_state(EMBODIED)
    assert '"Odette"' in elsewhere(frozenset({"odette"}), mine)
    known = mine.model_copy(update={"cast": (CastMember(name="Odette", link="n"),)})
    assert elsewhere(frozenset({"odette"}), known) == ""

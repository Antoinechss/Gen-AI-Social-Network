"""Payoffs (ADR 0080): an open thread lands within a few posts, a posted moment is never
told again, and a reply's line comes back at most once in a few days. Offline."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

from genai_social.agents.reasoning.brief import due_thread, one_kept_open
from genai_social.agents.reasoning.context import IdeaHint, PipelineContext
from genai_social.agents.reasoning.improvise import best
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.reply_checks import came_back, lines_lately
from genai_social.agents.reasoning.storyline import seed_state
from genai_social.agents.schemas.candidates import (
    CandidateMark,
    CandidatesRead,
    PostCandidate,
    PostCandidates,
)
from genai_social.agents.schemas.engagement import ReplyBatch, ReplyDraft
from genai_social.agents.schemas.loop import ColdRead, PostPlan
from genai_social.agents.schemas.memory import Brief, BriefThread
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
BOX = BriefThread(what="What is in Margaux's velvet box.", posts=2)
RACE = BriefThread(what="Who reaches the Marina first.", posts=1)
GLASSES = BriefThread(what="Whether the stranger finds my glasses.", kept_open=True)


def brief(*threads: BriefThread) -> Brief:
    return Brief(
        who="A robotics founder in San Francisco.",
        deep_want="Build the arm that folds laundry.",
        situation="On the roof, between Julien and Margaux.",
        threads=threads,
        last_posts=("Margaux walked up the stairs with a velvet box.",),
    )


def story(made: Brief):  # type: ignore[no-untyped-def]
    return seed_state(EMBODIED).model_copy(update={"brief": made})


def idea(text: str, people: int) -> IdeaHint:
    return IdeaHint(id=uuid4(), theme="the box", text=text, people=people)


def test_a_brief_saved_before_adr_0080_reads_its_threads_as_lines() -> None:
    old = Brief.model_validate(
        {"who": "w", "deep_want": "d", "situation": "s", "threads": ["The rent."]}
    )
    assert old.threads == (BriefThread(what="The rent."),)


def test_only_one_thread_is_kept_open_on_purpose() -> None:
    kept = one_kept_open((GLASSES, GLASSES.model_copy(update={"what": "Oslo."})))
    assert [t.kept_open for t in kept] == [True, False]


def test_a_thread_open_in_two_posts_is_due_and_a_new_one_waits() -> None:
    assert due_thread(story(brief(RACE))) is None
    old = BOX.model_copy(update={"posts": 3})
    assert due_thread(story(brief(BOX, RACE, old))) == (old, False)


def test_a_thread_kept_open_is_never_due_unless_people_keep_asking() -> None:
    state = story(brief(GLASSES.model_copy(update={"posts": 5})))
    assert due_thread(state) is None
    assert due_thread(state, idea("did the stranger find your glasses", 1)) is None
    asked = due_thread(state, idea("did the stranger find your glasses", 3))
    assert asked is not None and asked[1] and asked[0].what == GLASSES.what


def test_a_candidate_that_tells_a_posted_moment_again_loses_to_one_that_moves_on() -> (
    None
):
    read = CandidatesRead(
        marks=(
            CandidateMark(number=1, want_next=5, stranger=5, retells=True),
            CandidateMark(number=2, want_next=3, stranger=3),
            CandidateMark(number=3, want_next=2, stranger=2),
        )
    )
    kept, line = best(read)
    assert kept == 2 and "1: want 5, stranger 5, retells" in line


CANDIDATES = PostCandidates(
    candidates=tuple(
        PostCandidate(happens=f"Candidate {n}.", hook=f"Hook {n}", next=f"Next {n}")
        for n in (1, 2, 3)
    )
)
MARKS = CandidatesRead(
    marks=tuple(CandidateMark(number=n, want_next=4, stranger=4) for n in (1, 2, 3))
)


def planned(made: Brief, *plans: PostPlan):  # type: ignore[no-untyped-def]
    fakes = setup(EMBODIED, made, CANDIDATES, MARKS, ColdRead(score=5))
    fakes.llm.script(*plans)
    store = InMemoryStoryStore(clock=lambda: NOW)
    fakes.deps = replace(
        fakes.deps, story=store, story_mode="improvised", clock=lambda: NOW
    )
    result = asyncio.run(
        run_pipeline(
            build_pipeline(EMBODIED, fakes.deps), PipelineContext(persona=EMBODIED)
        )
    )
    assert result.context.plan is not None
    return fakes, result.context.plan


def test_every_candidate_lands_the_due_thread_and_the_plan_says_how() -> None:
    landed = plan("the velvet box").model_copy(
        update={"pays_off": "Margaux opens it: Julien's ring."}
    )
    fakes, made = planned(brief(BOX), plan("the velvet box"), landed)
    [candidates] = fakes.llm.prompts(PostCandidates)
    assert "This is due now" in candidates and BOX.what in candidates
    first, again = fakes.llm.prompts(PostPlan)[:2]
    assert "pays_off says how" not in first and "pays_off says how" in again
    assert made.pays_off == "Margaux opens it: Julien's ring."


def test_without_a_due_thread_the_plan_has_no_payoff_and_three_open_threads_are_full() -> (
    None
):
    three = (RACE, RACE.model_copy(update={"what": "Oslo."}), GLASSES)
    noisy = plan("the race").model_copy(update={"pays_off": "invented"})
    fakes, made = planned(brief(*three), noisy)
    [candidates] = fakes.llm.prompts(PostCandidates)
    assert "This is due now" not in candidates and "opens nothing new" in candidates
    assert "Leave pays_off empty" in fakes.llm.prompts(PostPlan)[0]
    assert made.pays_off == ""


def test_the_reader_is_shown_what_was_posted_before() -> None:
    fakes, _ = planned(brief(RACE), plan("the race"))
    [read] = fakes.llm.prompts(CandidatesRead)
    assert "Margaux walked up the stairs with a velvet box." in read
    assert "retells" in read


def test_a_reply_line_said_lately_comes_back_only_if_the_post_or_comment_says_it() -> (
    None
):
    lately = ["Ha, that smug face again.", "The chair stays warm for you."]
    assert came_back("Love that smug face.", lately) == "smug face"
    assert came_back("Your seat stays warm.", lately) == "stays warm"
    assert came_back("Love that smug face.", lately, "his smug face, again") is None
    # A stock line is a recycled line too.
    assert came_back("Good question, honestly.", ["Good question!"]) == "good question"
    assert came_back("At least it's a fair deal.", ["At least a fair one."]) is None


def test_the_lines_said_more_than_once_lately_are_named_to_the_reply() -> None:
    lately = ["No Oslo, smug face.", "Smug face strikes again.", "A box queue."]
    assert lines_lately(lately) == ["smug face"]
    assert lines_lately(lately, "the smug face") == []


def replies_after(earlier: str, hours_ago: float, text: str) -> list[str]:
    """The reply prompts of one comment answered with `text`, after `earlier` was said."""
    comment = human_comment("question")
    batch = ReplyBatch(replies=(ReplyDraft(comment_id=comment.comment_id, text=text),))
    fakes = setup(OTHER_CHARACTER, batch)
    fakes.llm.script(batch)
    fakes.memory.replies.append(reply_record(earlier, hours_ago=hours_ago))
    post = PostBatch(post_id=comment.post_id, comments=(comment,), budget=1)
    request = DraftPostRepliesInput(persona=OTHER_CHARACTER, batch=post)
    asyncio.run(EngagementActivities(fakes.deps).draft_post_replies(request))
    return fakes.llm.prompts(ReplyBatch)


def test_a_reply_saying_a_line_of_yesterday_again_is_drafted_again() -> None:
    assert len(replies_after("That smug face again.", 24, "Same smug face.")) == 2


def test_a_line_said_more_than_three_days_ago_may_come_back_once() -> None:
    assert len(replies_after("That smug face again.", 100, "Same smug face.")) == 1


def test_the_reply_prompt_names_the_lines_said_again_and_again_lately() -> None:
    comment = human_comment("question")
    batch = ReplyBatch(replies=(ReplyDraft(comment_id=comment.comment_id, text="Hi."),))
    fakes = setup(OTHER_CHARACTER, batch)
    for hours in (5, 30):
        fakes.memory.replies.append(reply_record("The chair stays warm.", hours))
    post = PostBatch(post_id=comment.post_id, comments=(comment,), budget=1)
    request = DraftPostRepliesInput(persona=OTHER_CHARACTER, batch=post)
    asyncio.run(EngagementActivities(fakes.deps).draft_post_replies(request))
    [prompt] = fakes.llm.prompts(ReplyBatch)
    assert "kept saying these" in prompt and "chair stays" in prompt
    assert "at most once in 3 days" in prompt

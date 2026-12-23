"""Improvised stories (ADR 0077): a brief after every post, three candidates and a reader."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from genai_social.agents.reasoning.brief import audience_line, needs_brief
from genai_social.agents.reasoning.context import NudgeHint, PipelineContext
from genai_social.agents.reasoning.hooks import on_post_approved
from genai_social.agents.reasoning.improvise import best
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.schemas.candidates import (
    CandidateMark,
    CandidatesRead,
    PostCandidate,
    PostCandidates,
)
from genai_social.agents.schemas.loop import (
    ColdRead,
    PostMetrics,
    PostPlan,
    PublishRequest,
)
from genai_social.agents.schemas.memory import (
    Brief,
    BriefPerson,
    BriefThread,
    MapUpdate,
    SeasonDraft,
    StoryUpdate,
)
from genai_social.agents.workflows.models import UpdateStoryInput
from genai_social.agents.workflows.reflection_activities import ReflectionActivities
from genai_social.fakes.story import InMemoryStoryStore
from tests.helpers import EMBODIED, plan, setup

NOW = datetime(2026, 12, 1, 20, tzinfo=UTC)
PID = EMBODIED.core.id

BRIEF = Brief(
    who="A cook in Porto. Opened a tiny counter in a market.",
    deep_want="Become a chef people cross the city for.",
    situation="At the market counter, with Marta, and the rent is due Friday.",
    people=(
        BriefPerson(name="Marta", who="my landlady", standing="she wants the rent"),
    ),
    threads=(BriefThread(what="Whether the rent is paid by Friday."),),
    last_posts=("I burnt the first batch in front of Marta.",),
)


def candidate(n: int) -> PostCandidate:
    return PostCandidate(
        happens=f"Candidate {n} happens at the counter.",
        hook=f"Hook {n}",
        next=f"Next {n}",
        people=("Marta",),
    )


CANDIDATES = PostCandidates(candidates=tuple(candidate(n) for n in (1, 2, 3)))


def marks(*pairs: tuple[int, int]) -> CandidatesRead:
    return CandidatesRead(
        marks=tuple(
            CandidateMark(number=n, want_next=w, stranger=s)
            for n, (w, s) in enumerate(pairs, start=1)
        )
    )


def improvised(*responses: object, nudges: "Nudges | None" = None):  # type: ignore[no-untyped-def]
    fakes = setup(
        EMBODIED,
        BRIEF,
        CANDIDATES,
        marks((3, 3), (5, 4), (4, 4)),
        ColdRead(score=5),
        *responses,
    )
    if not any(isinstance(r, PostPlan) for r in responses):
        # Each post about something else: the topic check drops one that comes back.
        fakes.llm.script(
            *(plan(t) for t in ("the burnt batch", "the keys", "the rent"))
        )
    store = InMemoryStoryStore(clock=lambda: NOW)
    fakes.deps = replace(
        fakes.deps, story=store, story_mode="improvised", clock=lambda: NOW
    )
    if nudges is not None:
        fakes.deps = replace(fakes.deps, nudges=nudges)
    return fakes, store


def run_post(fakes) -> PostPlan:  # type: ignore[no-untyped-def]
    result = asyncio.run(
        run_pipeline(
            build_pipeline(EMBODIED, fakes.deps), PipelineContext(persona=EMBODIED)
        )
    )
    assert result.status == "submitted" and result.context.plan is not None
    return result.context.plan


def publish(fakes, made: PostPlan, said: str = "I burnt it.") -> None:  # type: ignore[no-untyped-def]
    request = PublishRequest(
        request_id=uuid4(),
        persona_id=PID,
        plan=made,
        media_uri="fake://media/1.png",
        caption=said,
        said=said,
    )
    asyncio.run(on_post_approved(request, EMBODIED, fakes.deps, at=NOW))


def test_a_post_is_planned_from_the_brief_and_the_best_of_three() -> None:
    fakes, store = improvised()
    made = run_post(fakes)
    assert fakes.llm.count(SeasonDraft) == 0  # no season is written
    assert fakes.llm.count(Brief) == 1 and fakes.llm.count(PostCandidates) == 1
    assert fakes.llm.tiers(CandidatesRead) == {"mid"}
    [prompt] = fakes.llm.prompts(PostPlan)
    assert BRIEF.situation in prompt and "Candidate 2 happens" in prompt
    assert "love, breakups, family" in fakes.llm.prompts(PostCandidates)[0]
    assert made.source == "brief" and made.story_link is None
    picks = [r for r in store.trace if r.step == "post_pick"]
    assert picks and picks[0].reasoning.startswith("kept 2 (1: want 3, stranger 3")


def test_the_brief_is_written_again_after_each_published_post_only() -> None:
    fakes, store = improvised()
    made = run_post(fakes)
    run_post(fakes)  # nothing published in between: the same brief
    assert fakes.llm.count(Brief) == 1
    publish(fakes, made, "Marta took the keys back.")
    run_post(fakes)
    prompts = fakes.llm.prompts(Brief)
    assert len(prompts) == 2 and "Marta took the keys back." in prompts[1]
    version = asyncio.run(store.story_state(PID))
    assert version is not None and not needs_brief(version.state)


def test_the_deep_want_is_written_once_and_kept() -> None:
    fakes, store = improvised()
    made = run_post(fakes)
    fakes.llm.script(BRIEF.model_copy(update={"deep_want": "Something else now."}))
    publish(fakes, made)
    run_post(fakes)
    version = asyncio.run(store.story_state(PID))
    assert version is not None and version.state.deep_want == BRIEF.deep_want
    assert BRIEF.deep_want in fakes.llm.prompts(Brief)[1]


def test_the_reader_keeps_the_best_and_the_first_without_it() -> None:
    assert best(marks((3, 3), (4, 2), (3, 4)))[0] == 3  # 7 against 6 and 6
    assert best(marks((4, 3), (3, 4), (2, 2)))[0] == 1  # a tie: more want_next
    assert best(None) == (1, "unread: the first one is kept")


class Nudges:
    def __init__(self, text: str) -> None:
        self.hint = NudgeHint(id=uuid4(), text=text)
        self.taken: list[Sequence[UUID]] = []

    async def unused(self, persona_id: UUID, limit: int) -> list[NudgeHint]:
        return [self.hint]

    async def take(self, persona_id: UUID, key: str, ids: Sequence[UUID]) -> None:
        self.taken.append(ids)

    async def filming(self, *args: object) -> None:
        return None

    async def release(self, *args: object) -> None:
        return None

    async def mark_used(self, *args: object, **kwargs: object) -> None:
        return None


def test_a_nudge_is_private_and_played_in_two_posts_at_most() -> None:
    nudges = Nudges("A great chef offers you a job in New York.")
    fakes, _ = improvised(nudges=nudges)
    first = run_post(fakes)
    prompt = fakes.llm.prompts(PostCandidates)[0]
    assert "A great chef offers you a job in New York." in prompt
    assert "Never say or hint that anyone asked for it" in prompt
    assert first.source == "nudge" and first.nudge == nudges.hint.text
    # The brief says what is left: the next post goes on with it, never a third.
    fakes.llm.script(BRIEF.model_copy(update={"still_to_play": "Landing in New York."}))
    publish(fakes, first)
    fakes.deps = replace(fakes.deps, nudges=None)
    second = run_post(fakes)
    assert "Landing in New York." in fakes.llm.prompts(PostCandidates)[1]
    assert second.nudge == nudges.hint.text
    publish(fakes, second)
    third = run_post(fakes)
    assert third.nudge == "" and "New York" not in fakes.llm.prompts(PostCandidates)[2]


def test_a_plan_that_says_it_was_nudged_is_made_again() -> None:
    told = plan("the job").model_copy(
        update={"caption_draft": "You nudged me, so I go."}
    )
    fakes, _ = improvised(told, plan("the job"), nudges=Nudges("A job abroad."))
    run_post(fakes)
    prompts = fakes.llm.prompts(PostPlan)
    assert len(prompts) == 2 and "it says that someone nudged you" in prompts[1]


def test_what_the_audience_reacts_to_comes_from_numbers_only() -> None:
    def post(topic: str, likes: int) -> PostMetrics:
        return PostMetrics(
            post_id=uuid4(),
            format="image",
            topic=topic,
            published_at=NOW - timedelta(days=likes),
            views=100,
            likes=likes,
            comments=0,
            shares=0,
        )

    line = audience_line(
        [post(t, n) for t, n in (("a", 1), ("b", 9), ("c", 5), ("d", 2))]
    )
    assert 'most ["b", "c"]' in line and 'least ["d", "a"]' in line
    assert audience_line([post("a", 3)]) == ""


def test_the_daily_update_only_says_where_the_genial_is() -> None:
    fakes, store = improvised(MapUpdate(place="Porto", place_country="Portugal"))
    acts = ReflectionActivities(fakes.deps)
    assert asyncio.run(acts.update_story(UpdateStoryInput(persona=EMBODIED, at=NOW)))
    assert fakes.llm.count(StoryUpdate) == 0 and fakes.llm.count(SeasonDraft) == 0
    version = asyncio.run(store.story_state(PID))
    assert version is not None and version.state.place == "Porto"
    assert version.state.main_arc is None

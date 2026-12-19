"""An idea in the comments can become a post (ADR 0050): code picks it, the most people
first, one person while the audience is small, and at most 1 post in 8. Offline."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.hooks import on_post_approved
from genai_social.agents.reasoning.ideas import (
    choose_idea,
    claims_about,
    names_in,
    published_posts,
)
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.ports import IdeaRules
from genai_social.agents.reasoning.storyline import SIMPLE_STORY
from genai_social.agents.schemas.drafting import TextCritique
from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import AudienceSignal, MemoryEvent, NewSignal
from genai_social.fakes.story import InMemoryStoryStore
from tests.fakes import FakeDeps
from tests.helpers import OTHER_CHARACTER, human_comment, plan, setup, text_critique

PID = OTHER_CHARACTER.core.id
NOW = datetime(2026, 12, 2, 12, tzinfo=UTC)
DEFAULTS = IdeaRules()


def signal(theme: str, ids: Sequence[UUID]) -> AudienceSignal:
    return AudienceSignal(
        signal_id=uuid4(),
        created_at=NOW,
        day=NOW.date(),
        theme=theme,
        text=f"wants {theme}",
        comment_ids=tuple(ids),
    )


def post(at_hours_ago: int, idea: UUID | None = None) -> MemoryEvent:
    refs = (uuid4(), idea) if idea else (uuid4(),)
    return MemoryEvent(
        event_id=uuid4(),
        kind="post_published",
        text="Published a post",
        at=NOW - timedelta(hours=at_hours_ago),
        refs=refs,
    )


def pick(
    signals: Sequence[AudienceSignal],
    posts: Sequence[MemoryEvent],
    authors: dict[UUID, str],
    rules: IdeaRules = DEFAULTS,
) -> str | None:
    found = choose_idea(
        signals,
        published_posts(posts),
        authors,
        rules.small_audience,
        rules.crowd_people,
        rules.every,
    )
    return found.theme if found else None


def test_the_idea_most_people_raised_wins() -> None:
    a, b, c = uuid4(), uuid4(), uuid4()
    authors = {a: "ann", b: "bob", c: "cy"}
    one, two = signal("dinner", [a]), signal("boat", [b, c])
    assert pick([one, two], [], authors) == "boat"


def test_one_person_writing_twice_counts_once() -> None:
    a, b, c = uuid4(), uuid4(), uuid4()
    authors = {a: "ann", b: "ann", c: "cy"}
    loud, other = signal("loud", [a, b]), signal("other", [c])
    rules = IdeaRules(small_audience=1, crowd_people=2)
    assert pick([loud, other], [], authors, rules) is None


def test_once_the_audience_is_not_small_one_person_is_not_enough() -> None:
    ids = [uuid4() for _ in range(5)]
    authors = {i: f"person{n}" for n, i in enumerate(ids)}
    rules = IdeaRules(small_audience=5, crowd_people=3)
    lone, crowd = signal("lone", ids[:1]), signal("crowd", ids[2:])
    assert pick([lone], [], authors, rules) is None
    assert pick([lone, crowd], [], authors, rules) == "crowd"
    assert pick([lone], [], authors, replace(rules, small_audience=20)) == "lone"


def test_an_idea_whose_comments_are_gone_is_nobodys() -> None:
    assert pick([signal("gone", [uuid4()])], [], {}) is None


def test_at_most_one_post_in_eight_comes_from_the_comments() -> None:
    a = uuid4()
    ideas, authors = [signal("dinner", [a])], {a: "ann"}
    used = uuid4()
    assert pick(ideas, [post(1, used), post(2)], authors) is None
    seven = [post(n) for n in range(1, 8)]
    assert pick(ideas, [*seven[:6], post(7, used)], authors) is None
    assert pick(ideas, [*seven, post(8, used)], authors) == "dinner"


def test_an_idea_already_posted_is_not_taken_again() -> None:
    a = uuid4()
    one = signal("dinner", [a])
    again = pick([one], [*map(post, range(1, 8)), post(8, one.signal_id)], {a: "ann"})
    assert again is None


def with_idea(
    *scripted: object,
    theme: str = "neighbours",
    text: str = "cook a dinner for your neighbours",
) -> tuple[FakeDeps, InMemoryStoryStore]:
    fakes = setup(OTHER_CHARACTER, *scripted)
    store = InMemoryStoryStore()
    comment = human_comment("cook for your neighbours").model_copy(
        update={"created_at": NOW - timedelta(hours=1)}
    )
    fakes.platform.comments.append(comment)
    asyncio.run(
        store.add_signal(
            PID,
            NewSignal(
                day=NOW.date(),
                theme=theme,
                text=text,
                comment_ids=(comment.comment_id,),
            ),
        )
    )
    fakes.deps = replace(fakes.deps, story=store, clock=lambda: NOW)
    return fakes, store


def run(fakes: FakeDeps):  # type: ignore[no-untyped-def]
    steps = build_pipeline(OTHER_CHARACTER, fakes.deps)
    return asyncio.run(run_pipeline(steps, PipelineContext(persona=OTHER_CHARACTER)))


def test_an_idea_the_plan_takes_up_becomes_the_post_and_counts_once_published() -> None:
    fakes, store = with_idea(plan().model_copy(update={"uses_idea": True}))
    result = run(fakes)
    assert result.status == "submitted"
    [prompt] = fakes.llm.prompts(PostPlan)
    assert "neighbours: cook a dinner for your neighbours" in prompt
    assert "Take it up only if" in prompt and "only a claim" in prompt
    request = result.context.publish_request
    assert request is not None and result.context.idea is not None
    assert request.idea_id == result.context.idea.id
    asyncio.run(on_post_approved(request, OTHER_CHARACTER, fakes.deps, at=NOW))
    events = asyncio.run(store.events_since(PID, NOW - timedelta(days=1)))
    [published] = published_posts(events)
    assert published.refs == (request.request_id, request.idea_id)
    again = run(fakes)  # the next plan doesn't take another idea yet
    assert again.context.idea is None
    assert "Take it up only if" not in fakes.llm.prompts(PostPlan)[-1]


def test_the_plan_may_leave_an_idea_which_then_stays_open() -> None:
    fakes, _ = with_idea()
    result = run(fakes)
    request = result.context.publish_request
    assert result.context.idea is None and request is not None
    assert request.idea_id is None
    run(fakes)
    assert "Take it up only if" in fakes.llm.prompts(PostPlan)[-1]


def test_a_nudge_comes_before_an_idea() -> None:
    from tests.test_nudges_in_planning import FakeNudges

    fakes, _ = with_idea()
    fakes.deps = replace(fakes.deps, nudges=FakeNudges("go to the lake"))
    result = run(fakes)
    assert result.context.idea is None
    assert "cook a dinner" not in fakes.llm.prompts(PostPlan)[0]


def test_the_plan_asks_for_a_simple_story_and_the_critique_checks_it_once() -> None:
    fakes = setup(OTHER_CHARACTER, text_critique("replan"), text_critique())
    fakes.deps = replace(fakes.deps, clock=lambda: NOW)
    assert run(fakes).status == "submitted"
    assert all(SIMPLE_STORY in p for p in fakes.llm.prompts(PostPlan))
    first, second = fakes.llm.prompts(TextCritique)
    assert "within 3 seconds" in first and "within 3 seconds" not in second


# --- A claim is no idea (engine bench round 2: "the Rocco pic you promised") ---


def claim(theme: str, text: str) -> AudienceSignal:
    return signal(theme, [uuid4()]).model_copy(update={"text": text})


def test_the_names_of_an_idea_are_its_capitalised_words_inside_a_sentence() -> None:
    assert names_in("Share a Rocco photo. Several people say Elias promised one") == [
        "Rocco",
        "Elias",
    ]
    assert names_in("Léa told me you're moving to Oslo") == ["Oslo"]


def test_an_idea_that_takes_an_unknown_fact_about_the_genial_as_given_is_left_out() -> (
    None
):
    known = '{"display_name": "Elias", "city": "New York"}'
    rocco = claim(
        "Share a Rocco photo",
        "Several people want a proper Rocco picture and say Elias promised one.",
    )
    assert claims_about(rocco, known)
    assert claims_about(claim("Oslo", "Lea told everyone she is moving to Oslo"), known)
    pilot = claim("pilot", "They insist he was an airline pilot in Montreal before.")
    assert claims_about(pilot, known)
    # Said in a neutral way, it still rests on what the comment behind it claims.
    neutral = claim("Show the dog", "Share a clip of Rocco in the raincoat.")
    behind = {i: "Elias you promised to show us Rocco" for i in neutral.comment_ids}
    assert claims_about(neutral, known, behind)
    asked = {i: "would love to see Rocco!" for i in neutral.comment_ids}
    assert not claims_about(neutral, known, asked)
    # What the genial's own story holds may be taken as given.
    assert not claims_about(rocco, known + " Rocco has claimed the top shelf.")
    # An idea about something new is no claim, names or not.
    assert not claims_about(claim("walk", "Take a walk on the High Line"), known)
    assert not claims_about(
        claim("neighbours", "cook a dinner for your neighbours"), known
    )


def test_a_claim_never_becomes_the_post() -> None:
    fakes, _ = with_idea(
        theme="Rocco photo", text="People want the Rocco picture Elias promised them"
    )
    result = run(fakes)
    assert result.context.idea is None
    assert "Rocco" not in fakes.llm.prompts(PostPlan)[0]

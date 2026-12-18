"""The last engine fixes (ADR 0056). Offline."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from genai_social.agents.reasoning.character import caption_problems, named_traits
from genai_social.agents.reasoning.ideas import asks_for_dropped
from genai_social.agents.reasoning.kin import accepted_kin, invented_kin
from genai_social.agents.reasoning.reply_checks import echoes
from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import (
    AudienceSignal,
    FollowUp,
    NewSignal,
    StoryState,
)
from genai_social.entitlements import Standing, due, lost_post_retry
from tests.helpers import human_comment, plan
from tests.test_comment_ideas import NOW, PID, run, with_idea
from tests.test_nudges_in_planning import FakeNudges


def made(theme: str, text: str) -> AudienceSignal:
    return AudienceSignal(
        signal_id=uuid4(),
        created_at=NOW,
        day=NOW.date(),
        theme=theme,
        text=text,
        comment_ids=(uuid4(),),
    )


# --- 1. Fans can't bring back what the file dropped ---


def test_an_idea_asking_for_a_catchphrase_a_tic_or_the_old_object_is_ignored() -> None:
    for theme, text in (
        ("Catchphrase", "Wants him to say UNACCEPTABLE again"),
        ("The duck", "Wants to know where the duck is"),
        ("Tics", "Wants his usual tic back"),
    ):
        assert asks_for_dropped(made(theme, text), ())
    assert asks_for_dropped(
        made("Old object", "Wants the lucky ladle"), ("A dented ladle",)
    )
    assert not asks_for_dropped(
        made("Neighbours", "cook a dinner for your neighbours"), ("A dented ladle",)
    )


def test_such_an_idea_never_reaches_the_plan_but_a_nudge_still_does() -> None:
    fakes, store = with_idea()
    asyncio.run(
        store.add_signal(
            PID,
            NewSignal(
                day=NOW.date(),
                theme="Catchphrase",
                text="say UNACCEPTABLE again",
                comment_ids=(human_comment("say it again").comment_id,),
            ),
        )
    )
    run(fakes)
    assert "UNACCEPTABLE" not in fakes.llm.prompts(PostPlan)[0]
    fakes.deps = replace(
        fakes.deps, nudges=FakeNudges("shout UNACCEPTABLE at the pigeons")
    )
    run(fakes)
    assert "UNACCEPTABLE" in fakes.llm.prompts(PostPlan)[-1]


# --- 2. A reply never accepts a claim with a possessive ---


def test_my_sister_and_your_brother_accept_what_a_comment_claimed() -> None:
    own = "Juno lives in Lisbon and cooks. Her neighbour is Dona Odete."
    [found] = accepted_kin("Sam, my sister isn't in my books", own)
    assert found == "my sister"
    assert accepted_kin("Your brother was talking about me?", own, "your brother says")
    assert accepted_kin("Ha, no sister here, I promise", own) == ()
    # Their own relative is theirs to name; a relative the file has is hers.
    assert not accepted_kin("How is your sister?", own, "I cooked for my sister")
    assert not accepted_kin("My sister says hi", own + " Her sister Ana visits.")


def test_the_sister_thing_is_recognised_as_the_earlier_claim() -> None:
    before = "Remember your sister? She says you still owe her 50 euros"
    assert echoes("what happened with the sister thing lol", before)
    assert not echoes("love this", before)


# --- 3. Captions are the genial speaking, and never say a sentence twice ---


def test_a_caption_is_in_the_first_person_and_says_nothing_twice() -> None:
    ok = "I finally invited the whole building. Only one neighbour came."
    assert caption_problems(ok, "Juno Silva", "juno_downstairs") == []
    third = caption_problems("Juno finally invited the building.", "Juno Silva", "j")
    assert any("first person" in p for p in third)
    names = caption_problems("I think Juno's soup won.", "Juno Silva", "j")
    assert any("by name" in p for p in names)
    assert caption_problems("Hi, I'm Juno. I cook.", "Juno Silva", "j") == []
    twice = caption_problems(
        "I cooked. Dona Odete brought her own chair. Dona Odete brought her own chair.",
        "Juno Silva",
        "j",
    )
    assert any("twice" in p for p in twice)


# --- 4. An idea several people raised is posted within 2 days ---


def with_follow_up(crowd: bool):  # type: ignore[no-untyped-def]
    fakes, store = with_idea()
    comments = [
        human_comment("adopt the cat").model_copy(
            update={"created_at": NOW - timedelta(hours=1), "author_handle": name}
        )
        for name in ("maya", "priya", "leo")
    ]
    fakes.platform.comments.extend(comments)
    asyncio.run(
        store.add_signal(
            PID,
            NewSignal(
                day=NOW.date(),
                theme="the courtyard cat",
                text="adopt the courtyard cat",
                comment_ids=tuple(c.comment_id for c in comments[: 3 if crowd else 1]),
            ),
        )
    )
    yesterday = NOW.date() - timedelta(days=1)
    state = StoryState(
        follow_ups=(
            FollowUp(title="the parrot", opened_on=yesterday, last_on=yesterday),
        )
    )
    asyncio.run(store.save_story_state(PID, state, "reflection", "seed", ()))
    return fakes


def test_the_idea_three_people_asked_for_comes_before_the_parrot() -> None:
    fakes = with_follow_up(crowd=True)
    run(fakes)
    prompt = fakes.llm.prompts(PostPlan)[0]
    assert "courtyard cat" in prompt and "this post takes it up" in prompt
    assert "still going on" not in prompt


def test_one_persons_idea_still_waits_for_what_a_nudge_brought_in() -> None:
    fakes = with_follow_up(crowd=False)
    run(fakes)
    prompt = fakes.llm.prompts(PostPlan)[0]
    assert "still going on" in prompt and "this post takes it up" not in prompt


# --- 5. A nudge can't add a family or a past ---


def test_a_nudge_that_gives_a_family_is_planned_again_as_something_today() -> None:
    assert invented_kin("Our family farm sends eggs", "Juno cooks in Lisbon") == (
        "family",
    )
    assert invented_kin("I grew up cooking", "She grew up in Lisbon") == ()
    fakes, _ = with_idea()
    farm = plan("Eggs from my family farm").model_copy(
        update={"angle": "my mother's farm sends eggs"}
    )
    fine = plan("A box of eggs arrives")
    fakes.llm.script(farm, fine)
    fakes.deps = replace(
        fakes.deps, nudges=FakeNudges("Juno grew up on a farm she still runs")
    )
    result = run(fakes)
    prompts = fakes.llm.prompts(PostPlan)
    assert len(prompts) == 2
    assert "no new relative and no new past" in prompts[0]
    assert "which your life doesn't have" in prompts[1]
    assert result.context.plan is not None
    assert result.context.plan.topic == "A box of eggs arrives"


# --- 6. A lost post is planned again once ---

T = datetime(2026, 12, 18, 12, tzinfo=UTC)


def test_a_lost_post_gets_one_more_try_and_never_a_loop() -> None:
    hour = timedelta(hours=1)
    assert lost_post_retry([("dropped", T - hour)], T)
    assert not lost_post_retry([("published", T - hour)], T)
    assert not lost_post_retry([("dropped", T - 8 * hour)], T)  # too long ago
    # The retry itself was lost: back to the normal rhythm.
    assert not lost_post_retry([("dropped", T - hour), ("dropped", T - 2 * hour)], T)
    # An old drop doesn't make the new one a retry.
    assert lost_post_retry([("dropped", T - hour), ("dropped", T - 20 * hour)], T)
    assert lost_post_retry([("dropped", T - hour), ("published", T - 3 * hour)], T)


def test_a_retry_doesnt_wait_for_the_posts_to_be_spread_over_the_day() -> None:
    window = (9, 23)
    waiting = Standing(
        left=1, credits=0, per_week=7, last_try=T - timedelta(minutes=30)
    )
    assert not due(waiting, T, window)
    assert due(replace(waiting, retry=True), T, window)
    assert not due(replace(waiting, retry=True, left=0), T, window)
    assert not due(replace(waiting, retry=True), T.replace(hour=3), window)


# --- 7. The trait check ---


def test_a_trait_written_as_a_clause_or_used_as_a_label_is_found() -> None:
    traits = ("Admitting help is hard for me", "grumpy", "stubborn")
    assert named_traits("Admitting help is hard for me, so I climbed.", traits) == (
        traits[0],
    )
    assert named_traits("Grumpy? Maybe. Still cooking.", traits) == ("grumpy",)
    assert named_traits("Call me stubborn if you like", traits) == ("stubborn",)
    assert named_traits("my stubbornness won again", traits) == ("stubborn",)
    assert named_traits("I asked for help and it was easy", traits) == ()
    assert named_traits("Grumpy neighbour next door", traits) == ()

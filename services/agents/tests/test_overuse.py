"""No accessory and no side character in every post (ADR 0053). Offline."""

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from genai_social.agents.reasoning.added_prompt import identity_prompt
from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.hooks import on_post_approved
from genai_social.agents.reasoning.overuse import (
    MOST,
    WINDOW,
    can_leave_out,
    look_without,
    overused,
    shown_in,
)
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.storyline import published, seed_state
from genai_social.agents.schemas.loop import PostPlan
from genai_social.fakes.story import InMemoryStoryStore
from tests.helpers import OTHER_CHARACTER, plan, setup

NOW = datetime(2026, 12, 2, 9, tzinfo=UTC)


def test_what_was_in_too_many_of_the_last_posts_is_left_out() -> None:
    posts = [("dented big ladle", "a cat")] + [("ladle",)] * (MOST - 1)
    assert overused(posts) == ("dented big ladle",)
    assert overused(posts[: MOST - 1]) == ()
    assert overused(posts + [()] * WINDOW) == ()  # it comes back once it has rested


def test_what_the_next_post_is_about_is_never_left_out() -> None:
    posts = [("parrot",)] * MOST
    assert overused(posts, keep="the parrot learns a song") == ()


def test_a_post_shows_what_its_plan_lists_and_the_signature_items_it_names() -> None:
    shown = shown_in(
        ["angry neighbour", "ladle"],
        ["yellow apron", "dented big ladle"],
        ["She waves a ladle at the angry neighbour."],
    )
    assert shown == ("dented big ladle", "angry neighbour")


def test_the_look_loses_an_item_only_where_it_cuts_cleanly() -> None:
    juno = "A woman with a short black bob, a gap-toothed grin and a yellow apron over a striped top"
    assert look_without(juno, ["yellow apron"]) == (
        "A woman with a short black bob, a gap-toothed grin and a striped top"
    )
    man = "A man with round glasses and a grey beard"
    assert look_without(man, ["round glasses"]) == "A man with a grey beard"
    assert look_without("A man, a grey beard, a red scarf.", ["red scarf"]) == (
        "A man, a grey beard."
    )
    woven = "A woman whose apron strings are always loose"
    assert look_without(woven, ["apron"]) == woven


def test_a_garment_goes_under_or_buttoned_over_as_well() -> None:
    # The two looks of the engine bench whose posts were dropped: the plan left the garment
    # out, the look kept it, and the critique asked for a new spec twice.
    elias = (
        "A 28-year-old man with short tousled brown hair, light stubble and a sharp jaw, "
        "wearing a grey merino sweater over a white collar under a long charcoal wool coat"
    )
    assert look_without(elias, ["long charcoal wool coat"]) == elias.removesuffix(
        " under a long charcoal wool coat"
    )
    assert look_without(elias, ["coat"]) == look_without(elias, ["wool coat"])
    capucine = (
        "A 24-year-old woman with very long wavy hair, gold hoop earrings and an oversized "
        "charcoal blazer buttoned over matching wide trousers"
    )
    assert look_without(capucine, ["blazer"]) == (
        "A 24-year-old woman with very long wavy hair, gold hoop earrings and matching "
        "wide trousers"
    )


def test_an_item_the_look_cant_lose_cleanly_is_never_left_out() -> None:
    woven = "A woman whose apron strings are always loose"
    assert not can_leave_out(woven, "apron")
    assert can_leave_out(woven, "red kettle")  # not part of the look
    assert can_leave_out("A man with round glasses and a grey beard", "round glasses")


def test_the_signature_items_are_never_added_to_a_prompt() -> None:
    module = OTHER_CHARACTER.module
    look = identity_prompt(module)
    assert "Signature elements" not in look
    assert not any(
        s in look
        for s in module.signature_elements
        if s not in module.character_description
    )


def test_published_posts_are_counted_and_the_next_plan_leaves_the_overused_out() -> (
    None
):
    fakes = setup(OTHER_CHARACTER)
    store = InMemoryStoryStore()
    pid = OTHER_CHARACTER.core.id
    state = seed_state(OTHER_CHARACTER, date(2026, 12, 2))
    for _ in range(MOST):
        state = published(
            state, plan("x"), date(2026, 12, 2), nudged=False, shown=("a red kettle",)
        )
    asyncio.run(store.save_story_state(pid, state, "reflection", "seed", ()))
    deps = replace(fakes.deps, story=store, clock=lambda: NOW + timedelta(days=1))
    steps = build_pipeline(OTHER_CHARACTER, deps)
    result = asyncio.run(run_pipeline(steps, PipelineContext(persona=OTHER_CHARACTER)))
    assert result.context.plan is not None
    assert result.context.plan.leave_out == ("a red kettle",)
    assert "a red kettle" in fakes.llm.prompts(PostPlan)[0]
    request = result.context.publish_request
    assert request is not None
    asyncio.run(on_post_approved(request, OTHER_CHARACTER, deps))
    version = asyncio.run(store.story_state(pid))
    assert version is not None and len(version.state.recent_features) == MOST + 1


def test_the_plan_never_leaves_out_what_the_look_cant_lose() -> None:
    module = OTHER_CHARACTER.module.model_copy(
        update={"character_description": "A woman whose apron strings are always loose"}
    )
    persona = OTHER_CHARACTER.model_copy(update={"module": module})
    fakes = setup(persona)
    store = InMemoryStoryStore()
    state = seed_state(persona, date(2026, 12, 2))
    for _ in range(MOST):
        state = published(
            state,
            plan("x"),
            date(2026, 12, 2),
            nudged=False,
            shown=("apron", "a red kettle"),
        )
    asyncio.run(
        store.save_story_state(persona.core.id, state, "reflection", "seed", ())
    )
    deps = replace(fakes.deps, story=store, clock=lambda: NOW + timedelta(days=1))
    result = asyncio.run(
        run_pipeline(build_pipeline(persona, deps), PipelineContext(persona=persona))
    )
    assert result.context.plan is not None
    assert result.context.plan.leave_out == ("a red kettle",)

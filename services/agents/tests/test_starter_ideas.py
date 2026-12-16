"""Starter ideas: one per post, in order, for a persona's first posts."""

from typing import Any

import pytest
from pydantic import ValidationError

from genai_social.agents.reasoning.steps import persona_system_prompt, starter_idea
from genai_social.agents.schemas.loop import ContinuityVerdict, Observation, PostPlan
from genai_social.agents.schemas.persona import Persona
from tests.helpers import (
    EMBODIED,
    OBSERVATION,
    OTHER_KNOWLEDGE,
    contradiction,
    fact_check,
    run,
    setup,
)

IDEAS = ("Packing for the first trip", "Choosing where to go")


def with_ideas(persona: Persona = EMBODIED, ideas: Any = IDEAS) -> Persona:
    core = persona.core.model_dump() | {"starter_post_ideas": ideas}
    return Persona.model_validate(persona.model_dump() | {"core": core})


def after(posts: int | None) -> Observation:
    return OBSERVATION.model_copy(update={"submitted_posts": posts})


@pytest.mark.parametrize(
    ("posts", "idea"),
    [(0, IDEAS[0]), (1, IDEAS[1]), (2, None), (99, None), (None, None)],
)
def test_each_post_uses_the_next_idea_until_there_are_none(
    posts: int | None, idea: str | None
) -> None:
    assert starter_idea(with_ideas(), after(posts)) == idea
    assert starter_idea(EMBODIED, after(posts)) is None


@pytest.mark.parametrize("posts", [0, 1, 2])
def test_the_plan_only_gets_its_own_idea(posts: int) -> None:
    persona = with_ideas()
    fakes = setup(persona)
    fakes.platform.observation = after(posts)
    assert run(persona, fakes).status == "submitted"
    [prompt] = fakes.llm.prompts(PostPlan)
    assert [idea in prompt for idea in IDEAS] == [posts == 0, posts == 1]
    assert ("must be about this idea" in prompt) == (posts < 2)


def test_other_steps_never_see_the_ideas() -> None:
    prompt = persona_system_prompt(with_ideas())
    assert "starter_post_ideas" not in prompt
    assert not any(idea in prompt for idea in IDEAS)


def test_a_rejected_plan_is_made_again_with_the_same_idea() -> None:
    persona = with_ideas()
    fakes = setup(
        persona, contradiction("contradicts the backstory"), ContinuityVerdict()
    )
    fakes.platform.observation = after(0)
    assert run(persona, fakes).context.retries == 1
    prompts = fakes.llm.prompts(PostPlan)
    assert len(prompts) == 2 and all(IDEAS[0] in prompt for prompt in prompts)
    assert "contradicts the backstory" in prompts[1]
    assert "the idea itself can't work" in prompts[1]


def test_knowledge_posts_still_need_sources_and_a_fact_check() -> None:
    persona = with_ideas(OTHER_KNOWLEDGE)
    fakes = setup(persona)
    fakes.platform.observation = after(0)
    result = run(persona, fakes)
    assert result.status == "submitted" and result.context.sources is not None
    assert fakes.llm.count(type(fact_check())) == 1


def test_ideas_are_optional_short_and_not_blank() -> None:
    assert EMBODIED.core.starter_post_ideas == ()
    assert with_ideas(ideas=["  A trip  "]).core.starter_post_ideas == ("A trip",)
    for wrong in ("", "   ", "x" * 201):
        with pytest.raises(ValidationError):
            with_ideas(ideas=[wrong])

import asyncio
from uuid import uuid4

import pytest

from genai_social.agents.reasoning.hooks import on_post_approved, on_post_rejected
from genai_social.agents.schemas.loop import PostPlan, PublishRequest
from genai_social.agents.schemas.persona import Persona
from tests.test_pipeline import (
    EMBODIED,
    FACELESS,
    PARTIAL,
    plan,
    run,
    setup,
)


def request_for(persona: Persona) -> PublishRequest:
    return PublishRequest(
        persona_id=persona.core.id,
        plan=plan("air fryer"),
        media_uri="fake://media/1.mp4",
        caption="Crispy chickpeas in 12 minutes.",
    )


def test_approved_embodied_post_is_stored_and_logged_as_life_event() -> None:
    fakes = setup(EMBODIED)
    request = request_for(EMBODIED)

    asyncio.run(on_post_approved(request, EMBODIED, fakes.deps))

    [stored] = fakes.memory.posts
    assert stored.status == "approved"
    assert stored.model_copy(update={"status": "pending_review"}) == request
    assert fakes.memory.events == [
        "Posted about air fryer: five lunches under 20 euros"
    ]
    assert fakes.memory.feedback == []


@pytest.mark.parametrize("persona", [PARTIAL, FACELESS], ids=["partial", "faceless"])
def test_approved_non_embodied_post_is_stored_without_life_event(
    persona: Persona,
) -> None:
    fakes = setup(persona)

    asyncio.run(on_post_approved(request_for(persona), persona, fakes.deps))

    assert len(fakes.memory.posts) == 1
    assert fakes.memory.events == []


def test_approved_topic_is_deduplicated_by_the_next_faceless_run() -> None:
    fakes = setup(FACELESS, plan("air fryer"), plan("lentil soup"))
    asyncio.run(on_post_approved(request_for(FACELESS), FACELESS, fakes.deps))

    result = run(FACELESS, fakes)

    assert result.context.retries == 1
    assert fakes.platform.submitted[0].plan.topic == "lentil soup"


def test_rejected_post_only_records_feedback() -> None:
    fakes = setup(EMBODIED)

    asyncio.run(
        on_post_rejected(request_for(EMBODIED), EMBODIED, fakes.deps, "hands look off")
    )

    assert fakes.memory.feedback == [
        "Post on 'air fryer' (five lunches under 20 euros) was rejected: hands look off"
    ]
    assert fakes.memory.posts == []
    assert fakes.memory.events == []
    assert fakes.platform.submitted == []


def test_rejection_feedback_reaches_the_next_plan() -> None:
    fakes = setup(FACELESS)
    asyncio.run(
        on_post_rejected(request_for(FACELESS), FACELESS, fakes.deps, "too salesy")
    )

    run(FACELESS, fakes)

    plan_prompt = next(p for t, p in fakes.llm.calls if t is PostPlan)
    assert "was rejected: too salesy" in plan_prompt


@pytest.mark.parametrize("hook", ["approved", "rejected"])
def test_hooks_reject_request_from_another_persona(hook: str) -> None:
    fakes = setup(FACELESS)
    request = request_for(FACELESS).model_copy(update={"persona_id": uuid4()})

    with pytest.raises(ValueError, match="request belongs to persona"):
        if hook == "approved":
            asyncio.run(on_post_approved(request, FACELESS, fakes.deps))
        else:
            asyncio.run(on_post_rejected(request, FACELESS, fakes.deps, "nope"))
    assert fakes.memory.posts == [] and fakes.memory.feedback == []

import asyncio
from uuid import uuid4

import pytest

from genai_social.agents.reasoning.hooks import on_post_approved, on_post_rejected
from genai_social.agents.reasoning.ports import MediaSyncResult, TransientError
from genai_social.agents.schemas.loop import PostPlan, PublishRequest
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.media_sync_activities import MediaSyncActivities
from tests.helpers import (
    EMBODIED,
    OTHER_CHARACTER,
    plan,
    run,
    setup,
)


def request_for(persona: Persona) -> PublishRequest:
    return PublishRequest(
        request_id=uuid4(),
        persona_id=persona.core.id,
        plan=plan("air fryer"),
        media_uri="fake://media/1.mp4",
        caption="Crispy chickpeas in 12 minutes.",
    )


def test_approved_embodied_post_is_stored_and_logged_as_life_event() -> None:
    fakes = setup(EMBODIED)
    request = request_for(EMBODIED)

    asyncio.run(on_post_approved(request, EMBODIED, fakes.deps))

    assert fakes.platform.published_posts == [request.request_id]
    [stored] = fakes.memory.posts
    assert stored.status == "approved"
    assert stored.model_copy(update={"status": "pending_review"}) == request
    assert fakes.memory.events == [
        "Posted about air fryer: five lunches under 20 euros"
    ]
    assert fakes.memory.feedback == []


def test_retried_approval_stores_one_post_and_one_life_event() -> None:
    fakes = setup(EMBODIED)
    request = request_for(EMBODIED)

    for _ in range(2):  # the activity is retried after a partial failure
        asyncio.run(on_post_approved(request, EMBODIED, fakes.deps))

    assert len(fakes.memory.posts) == len(fakes.memory.events) == 1
    assert fakes.platform.published_posts == [request.request_id] * 2  # idempotent


def test_rejected_post_is_marked_rejected_and_feedback_recorded() -> None:
    fakes = setup(EMBODIED)
    request = request_for(EMBODIED)

    asyncio.run(on_post_rejected(request, EMBODIED, fakes.deps, "hands look off"))

    assert fakes.platform.rejected_posts == [(request.request_id, "hands look off")]
    assert fakes.platform.published_posts == []

    assert fakes.memory.feedback == [
        "Post on 'air fryer' (five lunches under 20 euros) was rejected: hands look off"
    ]
    assert fakes.memory.posts == []
    assert fakes.memory.events == []
    assert fakes.platform.submitted == []


def test_rejection_feedback_reaches_the_next_plan() -> None:
    fakes = setup(OTHER_CHARACTER)
    asyncio.run(
        on_post_rejected(
            request_for(OTHER_CHARACTER), OTHER_CHARACTER, fakes.deps, "too salesy"
        )
    )

    run(OTHER_CHARACTER, fakes)

    plan_prompt = fakes.llm.prompts(PostPlan)[0]
    assert "was rejected: too salesy" in plan_prompt


def test_legacy_requests_without_request_id_skip_the_platform() -> None:
    """Requests from before request_id existed never had a platform post."""
    fakes = setup(OTHER_CHARACTER)
    legacy = request_for(OTHER_CHARACTER).model_copy(update={"request_id": None})

    asyncio.run(on_post_approved(legacy, OTHER_CHARACTER, fakes.deps))
    asyncio.run(on_post_rejected(legacy, OTHER_CHARACTER, fakes.deps, "nope"))

    assert fakes.platform.published_posts == fakes.platform.rejected_posts == []
    assert len(fakes.memory.posts) == len(fakes.memory.feedback) == 1


@pytest.mark.parametrize("hook", ["approved", "rejected"])
def test_hooks_reject_request_from_another_persona(hook: str) -> None:
    fakes = setup(OTHER_CHARACTER)
    request = request_for(OTHER_CHARACTER).model_copy(update={"persona_id": uuid4()})

    with pytest.raises(ValueError, match="request belongs to persona"):
        if hook == "approved":
            asyncio.run(on_post_approved(request, OTHER_CHARACTER, fakes.deps))
        else:
            asyncio.run(on_post_rejected(request, OTHER_CHARACTER, fakes.deps, "nope"))
    assert fakes.memory.posts == [] and fakes.memory.feedback == []
    assert fakes.platform.published_posts == fakes.platform.rejected_posts == []


def test_media_is_made_public_only_once_the_post_is_published() -> None:
    fakes = setup(OTHER_CHARACTER)
    request = request_for(OTHER_CHARACTER)

    asyncio.run(on_post_approved(request, OTHER_CHARACTER, fakes.deps))

    assert fakes.public_media.published == [(request.media_uri, (request.request_id,))]


def test_rejected_media_is_never_made_public() -> None:
    fakes = setup(OTHER_CHARACTER)

    asyncio.run(
        on_post_rejected(
            request_for(OTHER_CHARACTER), OTHER_CHARACTER, fakes.deps, "off-brand"
        )
    )

    assert fakes.public_media.published == []


def test_a_media_failure_does_not_block_the_approval() -> None:
    fakes = setup(EMBODIED)
    fakes.public_media.error = TransientError("storage is down")

    asyncio.run(on_post_approved(request_for(EMBODIED), EMBODIED, fakes.deps))

    assert len(fakes.platform.published_posts) == 1
    assert len(fakes.memory.posts) == len(fakes.memory.events) == 1


def test_the_media_sync_workflow_runs_the_sync() -> None:
    fakes = setup(OTHER_CHARACTER)

    result = asyncio.run(MediaSyncActivities(fakes.deps).sync())

    assert (result, fakes.public_media.syncs) == (MediaSyncResult(published=1), 1)


def test_a_failed_purge_never_holds_the_media_sync_back() -> None:
    fakes = setup(EMBODIED)

    async def broken(at: object) -> int:
        raise RuntimeError("the database is busy")

    fakes.platform.purge_removed_comments = broken  # type: ignore[method-assign]

    asyncio.run(MediaSyncActivities(fakes.deps).sync())

    assert fakes.public_media.syncs == 1

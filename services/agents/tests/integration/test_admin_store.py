"""PostgresReviewStore: the review queue, pending lookups and decision history."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from genai_social.admin.store import PostgresReviewStore
from genai_social.agents.reasoning.ports import ReviewContext, WorkflowRef
from genai_social.agents.schemas.drafting import PostCritique
from genai_social.agents.schemas.loop import PublishRequest
from genai_social.agents.schemas.persona import Persona
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform import PostgresPlatformClient
from tests.helpers import (
    EMBODIED,
    FACELESS,
    NOTES,
    critique,
    plan,
    spec,
    text_critique,
)
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

NEW_CRITIQUE = PostCritique(text=text_critique())

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
FLAT_LAY = FACELESS.model_copy(
    update={"core": FACELESS.core.model_copy(update={"handle": "flat_lay"})}
)
RUN = WorkflowRef("post-mira-1", "run-1")


def request(persona: Persona, topic: str) -> PublishRequest:
    return PublishRequest(
        request_id=uuid4(),
        persona_id=persona.core.id,
        plan=plan(topic),
        media_uri=f"fake://media/{uuid4()}.mp4",
        caption=f"about {topic}",
    )


def rid(request: PublishRequest) -> UUID:
    assert request.request_id is not None
    return request.request_id


def test_queue_pending_and_history(db: str) -> None:
    oldest, newer = request(EMBODIED, "oldest"), request(FLAT_LAY, "newer")
    approved, rejected = request(EMBODIED, "approved"), request(FLAT_LAY, "rejected")
    legacy = request(FLAT_LAY, "legacy")  # submitted before runs were recorded

    async def submit(sessions: Sessions) -> None:
        personas = PostgresPersonaRepository(sessions)
        await personas.upsert(EMBODIED)
        await personas.upsert(FLAT_LAY)
        platform = PostgresPlatformClient(sessions, clock=lambda: NOW)
        context = ReviewContext(workflow=RUN, critique=critique("publish"))
        for submitted in (oldest, newer, approved, rejected):
            await platform.submit_for_review(submitted, context)
        await platform.submit_for_review(
            newer, ReviewContext(RUN, NEW_CRITIQUE, spec(), NOTES)
        )
        await platform.submit_for_review(legacy)
        await platform.mark_rejected(rid(rejected), "off-brand")  # decided at NOW
        later = PostgresPlatformClient(sessions, clock=lambda: NOW + timedelta(1))
        await later.publish_post(rid(approved))  # decided a day later

    run_db(db, submit)
    for minutes_ago, submitted in ((90, legacy), (60, oldest), (30, newer)):
        sql(
            db,
            "UPDATE platform.posts SET created_at = %s WHERE id = %s",
            NOW - timedelta(minutes=minutes_ago),
            rid(submitted),
        )

    async def read(sessions: Sessions) -> None:
        store = PostgresReviewStore(sessions)

        queue = await store.queue()  # pending only, oldest first
        assert [i.caption for i in queue] == [
            "about legacy",
            "about oldest",
            "about newer",
        ]
        unrecorded, first, second = queue
        assert unrecorded.workflow is None and unrecorded.critique is None
        assert (first.handle, first.archetype) == ("nova_chef", "embodied")
        assert (second.handle, second.archetype) == ("flat_lay", "faceless")
        assert first.workflow == RUN
        assert first.rationale == "Budget content performed best."
        assert first.critique == critique("publish")
        assert second.critique == NEW_CRITIQUE
        assert (second.spec, second.sources) == (spec(), NOTES)
        assert (first.spec, first.sources) == (None, None)
        assert first.hashtags == ("#mealprep",)
        assert first.expires_at == NOW - timedelta(minutes=60) + timedelta(hours=72)

        assert await store.pending(rid(oldest)) == first
        assert await store.pending(rid(approved)) is None

        history = await store.history()  # newest decision first
        assert [(d.caption, d.decision, d.reason, d.reviewed_at) for d in history] == [
            ("about approved", "approved", None, NOW + timedelta(1)),
            ("about rejected", "rejected", "off-brand", NOW),
        ]
        assert [d.caption for d in await store.history(limit=1)] == ["about approved"]

    run_db(db, read)

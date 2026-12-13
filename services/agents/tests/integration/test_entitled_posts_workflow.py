"""The platform schedule's workflow starts a post run for a spawned genial that is due, once,
and runs it as far as its claim (ADR 0043). Postgres and a Temporal dev server, fakes for
the model and the media: $0."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from temporalio.client import Client

from genai_social.agents.schemas.drafting import PostDraft
from genai_social.agents.schemas.persona import Cadence
from genai_social.agents.workflows.entitlement_activities import EntitlementActivities
from genai_social.agents.workflows.entitlement_workflow import EntitledPostsWorkflow
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.agents.workflows.worker import build_worker
from genai_social.db.engine import create_engine, create_sessions
from genai_social.db.entitlements import PostgresEntitlements
from genai_social.db.personas import PostgresPersonaRepository
from tests.factories import renamed
from tests.helpers import OTHER_CHARACTER, on_dev_server, persona_with, setup
from tests.integration.db import sql
from tests.integration.spawn_helpers import spawn, user
from tests.timing import wait_until

pytestmark = pytest.mark.integration

WHOLE_DAY = (0, 0)


def test_a_due_genial_gets_one_post_run_that_claims_its_entitlement(db: str) -> None:
    base = renamed(OTHER_CHARACTER, "made_entitled", id=uuid4())
    persona = base.model_copy(
        update={
            "core": base.core.model_copy(
                update={
                    "posting_cadence": Cadence(
                        posts_per_day=1, active_hours_utc=WHOLE_DAY
                    )
                }
            )
        }
    )
    pid = persona.core.id
    engine = create_engine(db)
    sessions = create_sessions(engine)
    store = PostgresEntitlements(sessions)

    async def claims() -> list[tuple[object, ...]]:
        return await asyncio.to_thread(
            sql, db, "SELECT kind, released_at FROM platform.entitlement_claims"
        )

    async def scenario(client: Client) -> None:
        await PostgresPersonaRepository(sessions).upsert(persona)
        sid = await asyncio.to_thread(
            lambda: spawn(db, user(db), persona_id=pid, status="spawned")
        )
        await asyncio.to_thread(
            sql,
            db,
            "UPDATE agent.personas SET published_at = now(), status = 'active' "
            "WHERE id = %s",
            pid,
        )
        # The ticket's post is a photo: its draft has no spoken line.
        fakes = setup(persona, PostDraft(caption="A caption."))
        deps = replace(fakes.deps, entitlements=store)
        queue = f"entitled-{uuid4()}"
        async with build_worker(client, deps, task_queue=queue, schedules_enabled=True):

            async def tick() -> list[str]:
                return await client.execute_workflow(
                    EntitledPostsWorkflow.run, id=f"tick-{uuid4()}", task_queue=queue
                )

            # No ticket yet: nothing to post, nothing starts.
            assert await tick() == []

            await store.grant_ticket(pid, sid, datetime.now(UTC))
            assert await tick() == ["made_entitled"]

            async def claimed() -> bool:
                return len(await claims()) == 1

            await wait_until(claimed, "the run's claim")

            async def in_review() -> bool:
                run = client.get_workflow_handle("post-made_entitled")
                return (
                    await run.query(PostWorkflow.status)
                ).outcome == "awaiting_review"

            # It goes all the way to the owner's review with its claim.
            await wait_until(in_review, "the post waiting for review")
            [(kind, released)] = await claims()
            assert (kind, released) == ("photo", None)
            # The run waits for review: another tick doesn't stack a second one.
            assert await tick() == []
            assert len(await claims()) == 1

    try:
        on_dev_server(scenario)
    finally:
        asyncio.run(engine.dispose())


def test_nothing_starts_unless_schedules_are_enabled() -> None:
    store = AsyncMock()
    deps = replace(setup(persona_with("made_off")).deps, entitlements=store)
    assert asyncio.run(EntitlementActivities(deps, enabled=False).start_due()) == []
    store.live.assert_not_called()

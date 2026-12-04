"""Review hooks against the real Postgres stores: retries change nothing."""

from uuid import uuid4

import pytest

from genai_social.agents.media_limits import load_video_limits
from genai_social.agents.reasoning.hooks import on_post_approved
from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.schemas.loop import PublishRequest
from genai_social.db.costs import PostgresCostLedger
from genai_social.db.engine import Sessions
from genai_social.db.memory import PostgresMemoryStore
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform import PostgresPlatformClient
from genai_social.fakes.embedder import FakeEmbedder
from genai_social.fakes.llm import CannedLLM
from genai_social.fakes.media import PlaceholderMedia
from genai_social.fakes.web import CannedPages
from genai_social.media.publishing import NoPublicMedia
from tests.helpers import EMBODIED, plan
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration


def test_on_post_approved_twice_logs_one_life_event_and_one_memory_post(
    db: str,
) -> None:
    request = PublishRequest(
        request_id=uuid4(),
        persona_id=EMBODIED.core.id,
        plan=plan("sourdough"),
        media_uri="fake://media/sourdough.png",
        caption="caption",
    )

    async def scenario(sessions: Sessions) -> None:
        personas = PostgresPersonaRepository(sessions)
        await personas.upsert(EMBODIED)
        deps = PipelineDeps(
            llm=CannedLLM(),
            media=PlaceholderMedia(),
            memory=PostgresMemoryStore(sessions, FakeEmbedder()),
            platform=PostgresPlatformClient(sessions),
            personas=personas,
            costs=PostgresCostLedger(sessions),
            pages=CannedPages(),
            video_limits=load_video_limits(),
            public_media=NoPublicMedia(),
        )
        await deps.platform.submit_for_review(request)
        for _ in range(2):  # the hook activity is retried
            await on_post_approved(request, EMBODIED, deps)

    run_db(db, scenario)
    assert sql(db, "SELECT request_id FROM agent.life_events") == [
        (request.request_id,)
    ]
    assert sql(db, "SELECT post_id, status FROM agent.post_memory") == [
        (request.request_id, "approved")
    ]
    assert sql(db, "SELECT status FROM platform.posts") == [("published",)]

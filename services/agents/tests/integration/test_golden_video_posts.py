"""The golden video import's look at a persona's posts, on Postgres."""

from uuid import uuid4

import pytest

from genai_social.agents.schemas.loop import PublishRequest
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform import PostgresPlatformClient
from genai_social.ops.golden_video import ExistingPost, posts_in
from tests.helpers import OTHER_CHARACTER, plan
from tests.integration.db import run_db

pytestmark = pytest.mark.integration


def test_posts_in_lists_the_personas_posts(db: str) -> None:
    persona = OTHER_CHARACTER

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(persona)
        posts_of = posts_in(sessions)
        assert await posts_of(persona.core.id) == []
        await PostgresPlatformClient(sessions).submit_for_review(
            PublishRequest(
                request_id=uuid4(),
                persona_id=persona.core.id,
                plan=plan(),
                media_uri="media://a.mp4",
                caption="a caption",
            )
        )
        assert await posts_of(persona.core.id) == [
            ExistingPost("pending_review", plan().format, "media://a.mp4")
        ]
        assert await posts_of(uuid4()) == []

    run_db(db, scenario)

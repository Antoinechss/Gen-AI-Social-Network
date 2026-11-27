"""The dev seed: one persona per archetype (one in knowledge mode), idempotent."""

import pytest

from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform import PostgresPlatformClient
from genai_social.dev.seed import PERSONAS, Seeded, seed
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration


def test_seed_is_idempotent_and_covers_every_archetype(db: str) -> None:
    async def scenario(sessions: Sessions) -> Seeded:
        await seed(sessions)
        seeded = await seed(sessions)  # second run changes nothing
        stored = await PostgresPersonaRepository(sessions).all()
        assert set(stored) == set(PERSONAS)
        platform = PostgresPlatformClient(sessions)
        for persona in PERSONAS:
            observation = await platform.observe(persona.core.id)
            assert len(observation.recent_posts) == 1
            assert observation.top_comments, persona.core.handle
        return seeded

    seeded = run_db(db, scenario)
    cores = [p.core for p in seeded.personas]
    assert sorted(c.archetype for c in cores) == ["embodied", "faceless", "partial"]
    assert [c.content_mode for c in cores].count("knowledge") == 1

    counts = sql(
        db,
        "SELECT (SELECT count(*) FROM agent.personas), "
        "(SELECT count(*) FROM platform.posts), "
        "(SELECT count(*) FROM platform.post_metrics), "
        "(SELECT count(*) FROM platform.comments WHERE NOT author_is_agent)",
    )
    assert counts == [(3, 3, 3, len(seeded.comment_ids))]

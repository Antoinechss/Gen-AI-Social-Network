"""PostgresStoryStore against a real database, through the same contract."""

import pytest

from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.story import PostgresStoryStore
from genai_social.fakes.embedder import FakeEmbedder
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql
from tests.story_contract import CHECKS

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("name", CHECKS)
def test_postgres_follows_the_contract(db: str, name: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        store = PostgresStoryStore(sessions, FakeEmbedder())
        await CHECKS[name](store, OTHER_CHARACTER.core.id)

    run_db(db, scenario)


def test_a_deleted_persona_takes_its_memory_with_it(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        store = PostgresStoryStore(sessions, FakeEmbedder())
        await CHECKS["canon"](store, OTHER_CHARACTER.core.id)
        await CHECKS["trace"](store, OTHER_CHARACTER.core.id)

    run_db(db, scenario)
    sql(db, "DELETE FROM agent.personas")
    for table in ("canon_facts", "memory_history", "decision_trace"):
        assert sql(db, f"SELECT count(*) FROM agent.{table}") == [(0,)]

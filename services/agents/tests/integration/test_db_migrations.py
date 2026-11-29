"""Alembic migrations upgrade and downgrade cleanly, and match the ORM models."""

import asyncio
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.engine import Connection

from genai_social.db.base import SCHEMAS
from genai_social.db.engine import create_engine
from genai_social.db.tables import metadata
from tests.integration.db import alembic_config, fresh_database, sql

pytestmark = pytest.mark.integration

EXPECTED_TABLES = {
    ("agent", "personas"),
    ("agent", "post_memory"),
    ("agent", "review_feedback"),
    ("agent", "life_events"),
    ("agent", "daily_reflections"),
    ("agent", "replies"),
    ("agent", "engagement_cursors"),
    ("agent", "llm_spend"),
    ("platform", "posts"),
    ("platform", "comments"),
    ("platform", "post_metrics"),
}


def tables(url: str) -> set[tuple[object, ...]]:
    return set(
        sql(
            url,
            "SELECT table_schema, table_name FROM information_schema.tables "
            "WHERE table_schema IN ('agent', 'platform')",
        )
    )


def schemas(url: str) -> set[object]:
    rows = sql(
        url,
        "SELECT schema_name FROM information_schema.schemata "
        "WHERE schema_name IN ('agent', 'platform')",
    )
    return {name for (name,) in rows}


def has_vector_extension(url: str) -> bool:
    return bool(sql(url, "SELECT 1 FROM pg_extension WHERE extname = 'vector'"))


def test_upgrade_and_downgrade_cleanly() -> None:
    with fresh_database("genai_migrations") as url:
        config = alembic_config(url)

        command.upgrade(config, "0001")
        assert has_vector_extension(url)
        assert schemas(url) == {"agent", "platform"}
        assert tables(url) == set()

        command.upgrade(config, "head")
        assert tables(url) == EXPECTED_TABLES
        hnsw = sql(
            url,
            "SELECT indexname FROM pg_indexes WHERE indexdef LIKE '%USING hnsw%' "
            "AND indexdef LIKE '%vector_cosine_ops%' ORDER BY indexname",
        )
        assert hnsw == [
            ("ix_life_events_embedding_hnsw",),
            ("ix_post_memory_topic_embedding_hnsw",),
        ]

        command.downgrade(config, "0001")
        assert tables(url) == set()
        assert schemas(url) == {"agent", "platform"}

        command.downgrade(config, "base")
        assert schemas(url) == set()
        assert not has_vector_extension(url)

        command.upgrade(config, "head")  # and back up again
        assert tables(url) == EXPECTED_TABLES


def test_models_match_migrations(migrated_db: str) -> None:
    def diff(connection: Connection) -> list[object]:
        context = MigrationContext.configure(
            connection,
            opts={
                "include_schemas": True,
                "include_name": lambda name, type_, _: (
                    type_ != "schema" or name in SCHEMAS
                ),
                "compare_type": True,
            },
        )
        return list(compare_metadata(context, metadata))

    async def main() -> list[object]:
        engine = create_engine(migrated_db)
        try:
            async with engine.connect() as connection:
                return await connection.run_sync(diff)
        finally:
            await engine.dispose()

    assert asyncio.run(main()) == []


def test_0006_replaces_reposts_with_dislikes_and_saves_keeping_data() -> None:
    """Existing snapshots survive in both directions; new counters read as 0."""
    with fresh_database("genai_migrations") as url:
        config = alembic_config(url)
        command.upgrade(config, "0005")
        persona, post = uuid4(), uuid4()
        sql(
            url,
            "INSERT INTO agent.personas (id, handle, status, archetype, data, "
            "schema_version) VALUES (%s, 'p', 'active', 'faceless', '{}', 1)",
            persona,
        )
        sql(
            url,
            "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
            "media_uri, status, published_at) VALUES "
            "(%s, %s, 'image', 't', 'c', 'm', 'published', now())",
            post,
            persona,
        )
        sql(
            url,
            "INSERT INTO platform.post_metrics (post_id, views, likes, comments, "
            "reposts, shares) VALUES (%s, 10, 4, 1, 3, 2)",
            post,
        )

        command.upgrade(config, "0006")
        assert sql(
            url,
            "SELECT views, likes, dislikes, saves, shares FROM platform.post_metrics",
        ) == [(10, 4, 0, 0, 2)]
        assert check_constraints(url) >= {
            "ck_post_metrics_dislikes_non_negative",
            "ck_post_metrics_saves_non_negative",
        }
        assert "ck_post_metrics_reposts_non_negative" not in check_constraints(url)

        command.downgrade(config, "0005")
        assert sql(url, "SELECT likes, reposts FROM platform.post_metrics") == [(4, 0)]
        assert "ck_post_metrics_reposts_non_negative" in check_constraints(url)
        assert sql(
            url,
            "SELECT column_default FROM information_schema.columns "
            "WHERE table_name = 'post_metrics' AND column_name = 'reposts'",
        ) == [(None,)]  # as 0002 created it


def check_constraints(url: str) -> set[object]:
    rows = sql(
        url,
        "SELECT conname FROM pg_constraint WHERE contype = 'c' "
        "AND conrelid = 'platform.post_metrics'::regclass",
    )
    return {name for (name,) in rows}

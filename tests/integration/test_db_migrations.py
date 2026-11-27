"""Alembic migrations upgrade and downgrade cleanly, and match the ORM models."""

import asyncio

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

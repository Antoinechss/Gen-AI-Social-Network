"""The query mappings match the database that services/agents' migrations build."""

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.dialects import postgresql

from platform_api.tables import AGENT_SCHEMA, PLATFORM_SCHEMA, Base

pytestmark = pytest.mark.integration

PARTIAL = {"personas", "posts", "comments"}
"""Tables also used by the agents, with columns this API doesn't need."""
NOT_MAPPED = {"post_metrics", "spawn_jobs", "spawn_media_voices"}
"""Written and read by services/agents only."""


def test_mapped_columns_match_the_migrated_database(migrated_db: str) -> None:
    dialect = postgresql.dialect()  # type: ignore[no-untyped-call]
    engine = create_engine(migrated_db)
    try:
        inspector = inspect(engine)
        for table in Base.metadata.sorted_tables:
            actual = {
                column["name"]: (
                    column["type"].compile(dialect),
                    column["nullable"],
                )
                for column in inspector.get_columns(table.name, schema=table.schema)
            }
            mapped = {
                column.name: (column.type.compile(dialect), column.nullable)
                for column in table.columns
            }
            if table.name in PARTIAL:
                actual = {name: actual.get(name) for name in mapped}  # type: ignore[misc]
            assert mapped == actual, table.name
            key = inspector.get_pk_constraint(table.name, schema=table.schema)
            assert {c.name for c in table.primary_key} == set(
                key["constrained_columns"]
            )
        platform = set(inspector.get_table_names(schema=PLATFORM_SCHEMA))
    finally:
        engine.dispose()
    mapped_tables = {
        table.name
        for table in Base.metadata.sorted_tables
        if table.schema != AGENT_SCHEMA
    }
    assert platform - NOT_MAPPED == mapped_tables

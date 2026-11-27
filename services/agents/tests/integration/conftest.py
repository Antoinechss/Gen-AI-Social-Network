from collections.abc import Iterator

import pytest
from alembic import command

from genai_social.db.tables import metadata
from tests.integration.db import alembic_config, fresh_database, sql


@pytest.fixture(scope="session")
def migrated_db() -> Iterator[str]:
    """One fresh database per test session, built by Alembic (not create_all)."""
    with fresh_database("genai_test") as url:
        command.upgrade(alembic_config(url), "head")
        yield url


@pytest.fixture
def db(migrated_db: str) -> str:
    """The session database, emptied before each test."""
    tables = ", ".join(f"{t.schema}.{t.name}" for t in metadata.sorted_tables)
    sql(migrated_db, f"TRUNCATE {tables} CASCADE")
    return migrated_db

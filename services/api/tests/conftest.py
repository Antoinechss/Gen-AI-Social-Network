"""Tests never read services/api/.env: they set their own environment and secret.

The environment must be set before anything else is imported.
"""

import os
from collections.abc import Iterator

os.environ["API_ENV_FILE"] = os.devnull
os.environ.pop("API_JWT_SECRET", None)

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from platform_api.app import create_app
from platform_api.security import AccessTokens
from platform_api.settings import Settings
from tests.contract import ContractClient
from tests.db import fresh_database, migrate, sql
from tests.world import World

TEST_SECRET = SecretStr("test-only-secret-" + "x" * 32)


@pytest.fixture(scope="session")
def migrated_db() -> Iterator[str]:
    """One fresh database per test session, built by Alembic."""
    with fresh_database() as url:
        migrate(url)
        yield url


@pytest.fixture
def db(migrated_db: str) -> str:
    """The session database, emptied before each test."""
    tables = sql(
        migrated_db,
        "SELECT format('%I.%I', table_schema, table_name) "
        "FROM information_schema.tables "
        "WHERE table_schema IN ('agent', 'platform')",
    )
    names = ", ".join(str(name) for (name,) in tables)
    sql(migrated_db, f"TRUNCATE {names} CASCADE")
    return migrated_db


@pytest.fixture
def settings(db: str) -> Settings:
    return Settings(database_url=db, jwt_secret=TEST_SECRET, rate_limits=False)


@pytest.fixture
def http(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def api(http: TestClient) -> ContractClient:
    return ContractClient(http)


@pytest.fixture
def world(db: str) -> World:
    return World(db, AccessTokens(TEST_SECRET))

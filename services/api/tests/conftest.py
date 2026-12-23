"""Tests never read services/api/.env: they set their own environment and secret.

The environment must be set before anything else is imported.
"""

import os
from collections.abc import Iterator
from pathlib import Path

os.environ["API_ENV_FILE"] = os.devnull
os.environ.pop("API_JWT_SECRET", None)

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from platform_api.app import create_app
from platform_api.email.fake import FakeSender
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
def media_dir(tmp_path: Path) -> Path:
    """Where the app looks for generated media: never services/agents/.media."""
    folder = tmp_path / "media"
    folder.mkdir()
    return folder


@pytest.fixture
def settings(db: str, media_dir: Path, tmp_path: Path) -> Settings:
    return Settings(
        database_url=db,
        jwt_secret=TEST_SECRET,
        rate_limits=False,
        popularity_enabled=False,  # test_popularity.py runs it by hand
        simulated_purchases=True,  # test_plans.py covers it off
        sharing_enabled=True,  # test_sharing.py covers it off
        media_storage="local",  # test_public_media.py covers s3
        media_dir=media_dir,
        thumbnail_dir=tmp_path / "thumbnails",
    )


@pytest.fixture
def http(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def mailer(http: TestClient) -> FakeSender:
    """What the API would have emailed (the fake sender's outbox)."""
    sender = http.app.state.services.mailer  # type: ignore[attr-defined]
    assert isinstance(sender, FakeSender)
    return sender


@pytest.fixture
def api(http: TestClient) -> ContractClient:
    return ContractClient(http)


@pytest.fixture
def world(db: str) -> World:
    return World(db, AccessTokens(TEST_SECRET))

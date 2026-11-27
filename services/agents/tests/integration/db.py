"""Helpers for integration tests against a real Postgres (pgvector)."""

import asyncio
import os
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic.config import Config
from sqlalchemy.engine import make_url

from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.settings import get_settings
from tests.timing import scaled

ROOT = Path(__file__).resolve().parents[2]


def server_url() -> str:
    """SQLAlchemy URL of the server tests create their databases on."""
    return os.environ.get("GENAI_TEST_DATABASE_URL") or get_settings().database_url


def libpq(url: str) -> str:
    """SQLAlchemy URL -> libpq URI for plain psycopg connections."""
    return (
        make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)
    )


def alembic_config(url: str) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False  # keep pytest's logging intact
    return config


@contextmanager
def fresh_database(prefix: str) -> Iterator[str]:
    """Create an empty database on the test server, yield its URL, then drop it."""
    admin = libpq(server_url())
    try:
        connection = psycopg.connect(
            admin, autocommit=True, connect_timeout=max(1, round(scaled(5)))
        )
    except psycopg.OperationalError as exc:
        if os.environ.get("GENAI_REQUIRE_DB"):
            raise
        pytest.skip(
            f"Postgres not reachable ({exc.__class__.__name__}); run "
            "`docker compose up -d` or set GENAI_TEST_DATABASE_URL"
        )
    name = f"{prefix}_{uuid4().hex[:10]}"
    with connection:
        connection.execute(f'CREATE DATABASE "{name}"')
    try:
        yield (
            make_url(server_url())
            .set(database=name)
            .render_as_string(hide_password=False)
        )
    finally:
        with psycopg.connect(admin, autocommit=True) as connection:
            connection.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def sql(url: str, query: str, *params: object) -> list[tuple[object, ...]]:
    """Run one SQL statement synchronously (`%s` placeholders) and return its rows."""
    with psycopg.connect(libpq(url), autocommit=True) as connection:
        cursor = connection.execute(query, params or None)
        return cursor.fetchall() if cursor.description else []


def run_db[T](url: str, scenario: Callable[[Sessions], Awaitable[T]]) -> T:
    """Run an async scenario with a fresh engine bound to this event loop."""

    async def main() -> T:
        engine = create_engine(url)
        try:
            return await scenario(create_sessions(engine))
        finally:
            await engine.dispose()

    return asyncio.run(main())

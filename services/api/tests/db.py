"""A real Postgres for tests, migrated by Alembic from services/agents."""

import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy.engine import make_url

from platform_api.settings import Settings

AGENTS = Path(__file__).resolve().parents[2] / "agents"


def server_url() -> str:
    """SQLAlchemy URL of the server tests create their databases on."""
    return os.environ.get("API_TEST_DATABASE_URL") or Settings().database_url


def libpq(url: str) -> str:
    return (
        make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)
    )


@contextmanager
def fresh_database() -> Iterator[str]:
    """Create an empty database, yield its URL, then drop it."""
    admin = libpq(server_url())
    try:
        connection = psycopg.connect(admin, autocommit=True, connect_timeout=5)
    except psycopg.OperationalError as exc:
        if os.environ.get("API_REQUIRE_DB"):
            raise
        pytest.skip(
            f"Postgres not reachable ({exc.__class__.__name__}); run "
            "`docker compose up -d` or set API_TEST_DATABASE_URL"
        )
    name = f"platform_api_test_{uuid4().hex[:10]}"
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


def migrate(url: str) -> None:
    """Runs in services/agents' own environment: this project doesn't depend on it."""
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env |= {"GENAI_DATABASE_URL": url, "GENAI_ENV_FILE": os.devnull}
    result = subprocess.run(
        ["uv", "run", "--frozen", "alembic", "upgrade", "head"],
        cwd=AGENTS,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        pytest.fail(f"alembic upgrade head failed:\n{result.stderr}", pytrace=False)


def sql(url: str, query: str, *params: object) -> list[tuple[object, ...]]:
    """Run one SQL statement (`%s` placeholders) and return its rows."""
    with psycopg.connect(libpq(url), autocommit=True) as connection:
        cursor = connection.execute(query, params or None)
        return cursor.fetchall() if cursor.description else []

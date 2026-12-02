"""Database backups: what is dumped, what is kept, and what a restore does first.

With a fake bucket and fake Postgres tools; scripts/alpha is tried against real ones
(docs/runbooks/alpha-hosting.md, "Try it on your computer").
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from pydantic import SecretStr

from genai_social.ops import backup
from genai_social.ops.backup import BackupFailed, Backups, BackupSettings

NOW = datetime(2026, 12, 20, 2, 30, tzinfo=UTC)
PASSWORDS = ("app-password", "temporal-password", "admin-password")


class FakeBucket:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def get_paginator(self, name: str) -> "FakeBucket":
        return self

    def paginate(self, Bucket: str, Prefix: str) -> list[dict[str, Any]]:
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        return [{"Contents": [{"Key": key} for key in keys]}]

    def upload_file(self, path: str, bucket: str, key: str) -> None:
        self.objects[key] = Path(path).read_bytes()

    def download_file(self, bucket: str, key: str, path: str) -> None:
        Path(path).write_bytes(self.objects[key])

    def put_object(self, Bucket: str, Key: str, Body: bytes) -> None:
        self.objects[Key] = Body

    def delete_object(self, Bucket: str, Key: str) -> None:
        self.objects.pop(Key, None)


class FakeTools:
    def __init__(self) -> None:
        self.commands: list[tuple[tuple[str, ...], dict[str, str]]] = []
        self.fail: str | None = None

    def __call__(self, command: Sequence[str], env: dict[str, str]) -> None:
        self.commands.append((tuple(command), env))
        if command[0] == self.fail:
            raise BackupFailed(f"{command[0]} failed")
        for word in command:
            if word.startswith("--file="):
                database = command[-1].removeprefix("--dbname=")
                Path(word.removeprefix("--file=")).write_text(f"dump of {database}")


def settings(**changes: Any) -> BackupSettings:
    values: dict[str, Any] = {
        "s3_endpoint": "http://s3.example",
        "s3_access_key_id": "key",
        "s3_secret_access_key": "secret",
        "s3_bucket": "backups",
        "database_url": "postgresql+psycopg://genai_app:app-password@db:5432/genai",
        "temporal_db_password": "temporal-password",
        "admin_user": "postgres",
        "admin_password": "admin-password",
    }
    return BackupSettings(**values | changes)


class Lab:
    def __init__(self, **changes: Any) -> None:
        self.bucket = FakeBucket()
        self.tools = FakeTools()
        self.now = NOW
        self.lines: list[str] = []
        self.backups = Backups(
            cast(Any, self.bucket),
            settings(**changes),
            run=self.tools,
            clock=lambda: self.now,
            out=self.lines.append,
        )

    def ran(self, tool: str) -> list[tuple[tuple[str, ...], dict[str, str]]]:
        return [(c, env) for c, env in self.tools.commands if c[0] == tool]


def test_a_backup_has_all_three_databases_and_a_manifest() -> None:
    lab = Lab()
    stamp = lab.backups.create()
    assert stamp == "20261220T023000Z"
    assert sorted(lab.bucket.objects) == [
        f"postgres/{stamp}/{name}"
        for name in (
            "app.dump",
            "manifest.json",
            "temporal.dump",
            "temporal_visibility.dump",
        )
    ]
    assert lab.backups.stored() == {stamp: True}


def test_passwords_are_never_on_a_command_line() -> None:
    lab = Lab()
    lab.backups.create()
    lab.backups.restore("latest")
    for command, _ in lab.tools.commands:
        leaked = any(p in word for p in PASSWORDS for word in command)
        assert not leaked, command[0]
    assert not any(p in line for p in PASSWORDS for line in lab.lines)


def test_without_our_own_temporal_only_the_app_is_dumped() -> None:
    lab = Lab(include_temporal=False, temporal_db_password=None)
    lab.backups.create()
    assert len(lab.ran("pg_dump")) == 1


def test_a_failed_dump_leaves_an_incomplete_backup_that_is_never_restored() -> None:
    lab = Lab()
    lab.tools.fail = "pg_dump"
    with pytest.raises(BackupFailed):
        lab.backups.create()
    assert all(not whole for whole in lab.backups.stored().values())
    with pytest.raises(BackupFailed, match="no complete backup"):
        lab.backups.restore("latest")


def test_backups_older_than_14_days_are_deleted() -> None:
    lab = Lab()
    stamps = []
    for days in (16, 15, 13, 0):
        lab.now = NOW - timedelta(days=days)
        stamps.append(lab.backups.create())
    assert list(lab.backups.stored()) == stamps[2:]


def test_the_newest_complete_backup_is_never_deleted() -> None:
    lab = Lab()
    lab.now = NOW - timedelta(days=40)
    only = lab.backups.create()
    lab.now = NOW - timedelta(days=30)
    lab.tools.fail = "pg_dump"
    with pytest.raises(BackupFailed):
        lab.backups.create()
    lab.now = NOW
    lab.backups.prune()
    assert lab.backups.stored() == {only: True}


def test_other_files_in_the_bucket_are_left_alone() -> None:
    lab = Lab()
    lab.bucket.objects = {"postgres/notes.txt": b"x", "other/20000101T000000Z/a": b"x"}
    lab.backups.prune()
    assert len(lab.bucket.objects) == 2


def test_a_restore_recreates_each_database_as_the_admin() -> None:
    lab = Lab()
    stamp = lab.backups.create()
    lab.tools.commands.clear()
    assert lab.backups.restore("latest") == stamp
    statements = [c[-1].removeprefix("--command=") for c, _ in lab.ran("psql")]
    assert statements[:3] == [
        'DROP DATABASE IF EXISTS "genai" WITH (FORCE)',
        'CREATE DATABASE "genai" OWNER "genai_app"',
        'REVOKE CONNECT, TEMPORARY ON DATABASE "genai" FROM PUBLIC',
    ]
    restores = lab.ran("pg_restore")
    assert [c[2] for c, _ in restores] == [
        "--dbname=genai",
        "--dbname=temporal",
        "--dbname=temporal_visibility",
    ]
    assert {env["PGUSER"] for _, env in restores} == {"postgres"}


@pytest.mark.parametrize("damage", ["changed", "missing"])
def test_a_damaged_backup_touches_no_database(damage: str) -> None:
    lab = Lab()
    stamp = lab.backups.create()
    key = f"postgres/{stamp}/temporal_visibility.dump"  # the last one
    if damage == "changed":
        lab.bucket.objects[key] = b"other"
    else:
        del lab.bucket.objects[key]
    lab.tools.commands.clear()
    with pytest.raises((BackupFailed, KeyError)):
        lab.backups.restore(stamp)
    assert lab.tools.commands == []


@pytest.mark.parametrize(
    "changes",
    [
        {"database_url": "postgresql://db/genai"},  # no user
        {"database_url": "not a url"},
        {"database_url": 'postgresql://a:b@db/gen"ai'},
        {"temporal_db_user": "x; DROP"},
        {"temporal_db_password": None},
    ],
)
def test_unusable_database_settings_are_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(BackupFailed) as error:
        backup.databases(settings(**changes))
    assert "password@" not in str(error.value)


def test_the_database_url_gives_the_connection() -> None:
    url = "postgresql+psycopg://u:p%40ss@db.example:6000/genai?sslmode=require"
    app = backup.databases(settings(database_url=url))[0]
    env = app.environment()
    assert (env["PGHOST"], env["PGPORT"], env["PGSSLMODE"]) == (
        "db.example",
        "6000",
        "require",
    )
    decoded = env["PGPASSWORD"] == "p@ss"
    assert decoded and isinstance(app.password, SecretStr)


def test_missing_settings_are_named_without_values(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BACKUP_S3_SECRET_ACCESS_KEY", "test-secret-value")
    assert backup.main(["list"]) == 1
    error = capsys.readouterr().err
    assert "BACKUP_S3_BUCKET" in error and "test-secret-value" not in error

"""Database backups in a bucket of their own: `python -m genai_social.ops.backup`.

  create                dump every database, upload, and delete backups older than the
                        retention (never the newest complete one)
  list                  the backups, newest last
  restore WHICH         "latest" or a name from `list`: drop and recreate every database
                        from it. Stop everything that uses them first
                        (scripts/alpha/restore.sh does)

Settings come from the environment (BACKUP_*). A backup is the dumps of the app database
and, with a self-hosted Temporal, of Temporal's two databases, plus a manifest that is
uploaded last: without it, a backup is incomplete and never restored.
"""

import argparse
import hashlib
import logging
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from genai_social.media.s3 import StorageUnavailable, call, s3_client
from genai_social.media.storage import NotOurMedia

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

PREFIX = "postgres/"
MANIFEST = "manifest.json"
STAMP = "%Y%m%dT%H%M%SZ"
STAMP_NAME = re.compile(r"^\d{8}T\d{6}Z$")
IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
"""Database and role names go into SQL, so only plain ones are accepted."""
DUMP_TIMEOUT_S = 3600

logger = logging.getLogger(__name__)


class BackupFailed(RuntimeError):
    """Never includes a password."""


class BackupSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BACKUP_",
        env_ignore_empty=True,
        hide_input_in_errors=True,
        extra="ignore",
    )

    s3_endpoint: str
    s3_region: str = "auto"
    s3_access_key_id: SecretStr
    s3_secret_access_key: SecretStr
    s3_bucket: str
    """Only for backups, with keys of its own."""

    retention_days: int = Field(default=14, ge=1)

    database_url: SecretStr
    """The app database, as the services use it (a SQLAlchemy URL)."""

    include_temporal: bool = True
    """False with a Temporal we don't host (Temporal Cloud)."""

    temporal_db_host: str = "postgres"
    temporal_db_port: int = 5432
    temporal_db_user: str = "temporal"
    temporal_db_password: SecretStr | None = None
    temporal_db_name: str = "temporal"
    temporal_visibility_db_name: str = "temporal_visibility"
    temporal_db_sslmode: str | None = None

    admin_user: str | None = None
    """For restore: a role that may drop and create the databases (and the vector
    extension). By default each database's own user."""

    admin_password: SecretStr | None = None


@dataclass(frozen=True)
class Database:
    role: str
    """What it's for, which names its dump: app, temporal or temporal_visibility."""
    name: str
    host: str
    port: int
    user: str
    password: SecretStr
    sslmode: str | None = None

    def environment(
        self, user: str | None = None, password: SecretStr | None = None
    ) -> dict[str, str]:
        """libpq's variables: a password never goes on a command line."""
        env = {
            "PATH": os.environ.get("PATH", os.defpath),
            "PGHOST": self.host,
            "PGPORT": str(self.port),
            "PGUSER": user or self.user,
            "PGPASSWORD": (password or self.password).get_secret_value(),
            "PGCONNECT_TIMEOUT": "10",
        }
        if self.sslmode:
            env["PGSSLMODE"] = self.sslmode
        return env


def databases(settings: BackupSettings) -> tuple[Database, ...]:
    try:
        url = make_url(settings.database_url.get_secret_value())
    except (ArgumentError, ValueError):
        url = None
    if url is None or not (url.host and url.database and url.username):
        raise BackupFailed("BACKUP_DATABASE_URL needs a host, a user and a database")
    sslmode = url.query.get("sslmode")
    found = [
        Database(
            "app",
            url.database,
            url.host,
            url.port or 5432,
            url.username,
            SecretStr(str(url.password or "")),
            sslmode if isinstance(sslmode, str) else None,
        )
    ]
    if settings.include_temporal:
        password = settings.temporal_db_password
        if password is None:
            raise BackupFailed(
                "set BACKUP_TEMPORAL_DB_PASSWORD, or BACKUP_INCLUDE_TEMPORAL=false"
            )
        found += [
            Database(
                role,
                name,
                settings.temporal_db_host,
                settings.temporal_db_port,
                settings.temporal_db_user,
                password,
                settings.temporal_db_sslmode,
            )
            for role, name in (
                ("temporal", settings.temporal_db_name),
                ("temporal_visibility", settings.temporal_visibility_db_name),
            )
        ]
    for database in found:
        for value in (database.name, database.user):
            if not IDENTIFIER.match(value):
                raise BackupFailed(f"not a plain database or role name: {value!r}")
    return tuple(found)


class Dump(BaseModel):
    role: str
    bytes: int
    sha256: str


class Manifest(BaseModel):
    dumps: tuple[Dump, ...]


Runner = Callable[[Sequence[str], dict[str, str]], None]


def run_tool(command: Sequence[str], env: dict[str, str]) -> None:
    """Run pg_dump, pg_restore or psql. Their messages never contain the password."""
    try:
        done = subprocess.run(
            command,
            env=env,
            capture_output=True,
            timeout=DUMP_TIMEOUT_S,
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BackupFailed(f"{command[0]} failed: {type(exc).__name__}") from None
    if done.returncode:
        last = done.stderr.decode("utf-8", "replace").strip().splitlines()[-10:]
        raise BackupFailed(f"{command[0]} failed:\n" + "\n".join(last))


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


class Backups:
    def __init__(
        self,
        client: "S3Client",
        settings: BackupSettings,
        run: Runner = run_tool,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        out: Callable[[str], None] = print,
    ) -> None:
        self._client = client
        self._bucket = settings.s3_bucket
        self._settings = settings
        self._run = run
        self._clock = clock
        self._out = out

    # --- The bucket ---

    def _keys(self) -> tuple[str, ...]:
        def listing() -> tuple[str, ...]:
            pages = self._client.get_paginator("list_objects_v2")
            return tuple(
                item["Key"]
                for page in pages.paginate(Bucket=self._bucket, Prefix=PREFIX)
                for item in page.get("Contents", ())
            )

        return call(self._bucket, listing)

    def stored(self) -> dict[str, bool]:
        """Every backup's name, oldest first, and whether it is complete."""
        found: dict[str, bool] = {}
        for key in self._keys():
            stamp, _, file = key.removeprefix(PREFIX).partition("/")
            if STAMP_NAME.match(stamp) and file:
                found[stamp] = found.get(stamp, False) or file == MANIFEST
        return dict(sorted(found.items()))

    # --- Commands ---

    def create(self) -> str:
        targets = databases(self._settings)
        stamp = self._clock().astimezone(UTC).strftime(STAMP)
        dumps = []
        with tempfile.TemporaryDirectory(prefix="backup-") as folder:
            for database in targets:
                path = Path(folder) / f"{database.role}.dump"
                self._run(
                    (
                        "pg_dump",
                        "--format=custom",
                        f"--file={path}",
                        f"--dbname={database.name}",
                    ),
                    database.environment(),
                )
                key = f"{PREFIX}{stamp}/{path.name}"
                call(
                    key,
                    lambda p=path, k=key: self._client.upload_file(  # type: ignore[misc]
                        str(p), self._bucket, k
                    ),
                )
                size = path.stat().st_size
                dumps.append(Dump(role=database.role, bytes=size, sha256=_sha256(path)))
                self._out(f"uploaded {database.name} ({size} bytes)")
        body = Manifest(dumps=tuple(dumps)).model_dump_json().encode()
        key = f"{PREFIX}{stamp}/{MANIFEST}"
        call(
            key,
            lambda: self._client.put_object(Bucket=self._bucket, Key=key, Body=body),
        )
        self._out(f"backup {stamp} is complete")
        self.prune()
        return stamp

    def prune(self) -> tuple[str, ...]:
        """Delete backups older than the retention, but never the newest complete one."""
        stored = self.stored()
        complete = [stamp for stamp, whole in stored.items() if whole]
        oldest = self._clock().astimezone(UTC) - timedelta(
            days=self._settings.retention_days
        )
        limit = oldest.strftime(STAMP)
        old = tuple(s for s in stored if s < limit and s not in complete[-1:])
        for key in self._keys():
            if key.removeprefix(PREFIX).partition("/")[0] in old:
                call(
                    key,
                    lambda k=key: self._client.delete_object(  # type: ignore[misc]
                        Bucket=self._bucket, Key=k
                    ),
                )
        for stamp in old:
            self._out(f"deleted old backup {stamp}")
        return old

    def _download(self, key: str, path: Path) -> None:
        call(key, lambda: self._client.download_file(self._bucket, key, str(path)))

    def restore(self, which: str) -> str:
        targets = databases(self._settings)
        complete = [stamp for stamp, whole in self.stored().items() if whole]
        if which == "latest" and complete:
            which = complete[-1]
        if which not in complete:
            raise BackupFailed(f"there is no complete backup named {which!r}")
        with tempfile.TemporaryDirectory(prefix="restore-") as folder:
            manifest_path = Path(folder) / MANIFEST
            self._download(f"{PREFIX}{which}/{MANIFEST}", manifest_path)
            try:
                manifest = Manifest.model_validate_json(manifest_path.read_bytes())
            except ValidationError:
                raise BackupFailed(f"the manifest of {which} isn't valid") from None
            dumps = {dump.role: dump for dump in manifest.dumps}
            missing = [d.role for d in targets if d.role not in dumps]
            if missing:
                raise BackupFailed(f"{which} has no dump of: {', '.join(missing)}")
            # Everything is downloaded and checked before any database is touched.
            for database in targets:
                path = Path(folder) / f"{database.role}.dump"
                self._download(f"{PREFIX}{which}/{path.name}", path)
                if _sha256(path) != dumps[database.role].sha256:
                    raise BackupFailed(f"{path.name} of {which} is damaged")
            for database in targets:
                self._replace(database, Path(folder) / f"{database.role}.dump")
                self._out(f"restored {database.name} from {which}")
        return which

    def _replace(self, database: Database, dump: Path) -> None:
        admin = database.environment(
            self._settings.admin_user, self._settings.admin_password
        )
        for statement in (
            f'DROP DATABASE IF EXISTS "{database.name}" WITH (FORCE)',
            f'CREATE DATABASE "{database.name}" OWNER "{database.user}"',
            # As on a new server: other services' roles can't connect.
            f'REVOKE CONNECT, TEMPORARY ON DATABASE "{database.name}" FROM PUBLIC',
        ):
            self._run(
                (
                    "psql",
                    "--no-psqlrc",
                    "--set=ON_ERROR_STOP=1",
                    "--dbname=postgres",
                    f"--command={statement}",
                ),
                admin,
            )
        self._run(
            (
                "pg_restore",
                "--exit-on-error",
                f"--dbname={database.name}",
                str(dump),
            ),
            admin,
        )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="genai_social.ops.backup",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create")
    commands.add_parser("list")
    commands.add_parser("restore").add_argument("which")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    logging.basicConfig(level=logging.WARNING)
    try:
        settings = BackupSettings()  # type: ignore[call-arg]
    except ValidationError as exc:
        names = ", ".join(
            f"BACKUP_{str(error['loc'][0]).upper()}" for error in exc.errors()
        )
        print(f"failed: missing or invalid settings: {names}", file=sys.stderr)
        return 1
    client = s3_client(
        endpoint=settings.s3_endpoint,
        region=settings.s3_region,
        access_key_id=settings.s3_access_key_id,
        secret_access_key=settings.s3_secret_access_key,
    )
    backups = Backups(client, settings)
    try:
        if args.command == "create":
            backups.create()
        elif args.command == "restore":
            backups.restore(args.which)
        else:
            for stamp, whole in backups.stored().items():
                print(stamp if whole else f"{stamp} (incomplete)")
    except (BackupFailed, StorageUnavailable, NotOurMedia) as exc:
        print(f"failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

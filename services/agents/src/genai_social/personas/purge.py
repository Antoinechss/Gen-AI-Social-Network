"""Purging genials for good (ADR 0047).

    personas purge HANDLE... --export DIR --backup NAME [--apply]

Deletes a genial's rows, its files in the private and public buckets, its assets and its
Temporal schedules and histories, and reserves its handle. Nothing is deleted unless:

- the export folder verifies against its SHA256SUMS, and holds every handle;
- what the database holds now (posts, comments, media) is what the export recorded;
- a backup was made after the export (`--backup` is its name, as `backup.sh list` shows);
- no workflow of these genials is running;
- none of them is a person's genial, and no other genial uses one of their files.

Without --apply it prints exactly what would go, and touches nothing. The rows go in one
transaction, the handles' reservation with them. Files go after it, listed from the export
(the database no longer knows them), so a run that stopped part way is repeated with the
same command: it skips what is already gone.
"""

import re
import shutil
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text

from genai_social.agents.reasoning.ports import MediaSyncResult
from genai_social.agents.schemas.shared import ASSETS_ROOT
from genai_social.db.engine import Sessions
from genai_social.media.storage import MediaStorage
from genai_social.personas import inventory
from genai_social.personas.export import ExportError, verify
from genai_social.personas.inventory import Inventory, Table
from genai_social.personas.old_runs import Runs

BACKUP_NAME = re.compile(r"^(\d{8}T\d{6})Z$")


class PurgeError(RuntimeError):
    pass


@dataclass
class Checked:
    manifest: dict[str, Any]
    present: list[Inventory]
    """The genials still in the database."""
    gone: list[str]
    """In the export but no longer in the database: a repeated run, files only."""
    schedules: dict[str, list[str]] = field(default_factory=dict)
    closed: dict[str, int] = field(default_factory=dict)


def backup_time(name: str) -> datetime:
    match = BACKUP_NAME.match(name)
    if match is None:
        raise PurgeError(
            f"--backup: {name!r} isn't a backup name (like 20261214T101500Z): "
            "see `backup.sh list`"
        )
    return datetime.strptime(match.group(1), "%Y%m%dT%H%M%S").replace(tzinfo=UTC)


async def check(
    sessions: Sessions,
    handles: Iterable[str],
    export_dir: Path,
    backup: str,
    runs: Runs | None,
    assets_dir: Path,
) -> Checked:
    """Every guard. Raises PurgeError (or ExportError) on the first that fails."""
    wanted = list(dict.fromkeys(handles))
    try:
        manifest = verify(export_dir)
    except ExportError as exc:
        raise PurgeError(str(exc)) from None
    except OSError as exc:
        raise PurgeError(
            f"can't read the export {export_dir}: {type(exc).__name__}. The admin tool runs as "
            "user 10001: `sudo chown -R 10001:10001 /opt/genial/exports`"
        ) from None
    exported = manifest["genials"]
    if unexported := [h for h in wanted if h not in exported]:
        raise PurgeError(f"not in the export: {', '.join(unexported)}")
    made = datetime.fromisoformat(manifest["created_at"])
    if backup_time(backup) < made:
        raise PurgeError(
            f"the backup {backup} is older than the export ({manifest['created_at']}): "
            "make a new one with backup.sh"
        )
    async with sessions() as session:
        existing = set(
            await session.scalars(
                text("SELECT handle FROM agent.personas WHERE handle = ANY(:h)"),
                {"h": wanted},
            )
        )
    present = await inventory.gather(
        sessions, [h for h in wanted if h in existing], assets_dir=assets_dir
    )
    for inv in present:
        _guard(inv, exported[inv.handle])
    if shared := await inventory.shared_media(sessions, present):
        raise PurgeError(
            "another genial uses files of these: "
            + ", ".join(f"{name} (@{who})" for name, who in sorted(shared.items())[:5])
        )
    checked = Checked(manifest, present, [h for h in wanted if h not in existing])
    if runs is not None:
        for handle in wanted:
            if busy := await runs.running(handle):
                raise PurgeError(f"@{handle} has a running workflow: {busy[0]}")
            checked.schedules[handle] = await runs.schedules(handle)
            checked.closed[handle] = await runs.closed(handle)
    return checked


def _guard(inv: Inventory, recorded: dict[str, Any]) -> None:
    if inv.owned:
        raise PurgeError(f"@{inv.handle} is a person's genial: it is never purged")
    if list(inv.assets) != recorded["assets"]:
        raise PurgeError(
            f"@{inv.handle}'s assets changed since the export "
            f"({len(recorded['assets'])} file(s) then, {len(inv.assets)} now): export again"
        )
    if inv.essential() != recorded["essential"]:
        changed = [
            f"{k}: {recorded['essential'].get(k)} -> {v}"
            for k, v in inv.essential().items()
            if recorded["essential"].get(k) != v
        ]
        raise PurgeError(
            f"@{inv.handle} changed since the export ({'; '.join(changed)}): export again"
        )


def describe(
    checked: Checked, runs_known: bool, out: Callable[[str], None] = print
) -> None:
    """What --apply would remove: exact counts."""
    exported = checked.manifest["genials"]
    for inv in checked.present:
        rows = {n: c for n, c in inv.tables.items() if c and n != "agent.personas"}
        out(f"@{inv.handle}")
        out(
            f"  database: 1 persona, {inv.posts} post(s) ({inv.published} published), "
            f"{inv.comments_on_posts} comment(s) on them, {inv.comments_by_genial} "
            "comment(s) of its own (also on other genials' posts)"
        )
        out(
            "  rows by table: "
            + (", ".join(f"{k} {v}" for k, v in sorted(rows.items())))
        )
        out(
            f"  private bucket: {len(inv.media_names)} file(s); assets: "
            f"{len(inv.assets)} file(s) in {ASSETS_ROOT / inv.handle}"
        )
    for handle in checked.gone:
        n = len(exported[handle]["media"])
        out(
            f"@{handle}: already out of the database; {n} bucket file(s) left to remove, "
            f"assets folder removed if still there ({len(exported[handle]['assets'])} file(s) "
            "were exported)"
        )
    if runs_known:
        for handle, found in checked.schedules.items():
            out(
                f"@{handle} Temporal: {len(found)} schedule(s) "
                f"({', '.join(found) or 'none'}), {checked.closed[handle]} closed "
                "workflow history(ies)"
            )
    else:
        out("Temporal: not reached from here (apply refuses without it)")
    reserved = [inv.handle for inv in checked.present] + checked.gone
    out("handles reserved for good: " + ", ".join(reserved))


async def delete_rows(
    sessions: Sessions,
    found: list[Inventory],
    all_tables: tuple[Table, ...],
    *,
    reserved_because: str | None = None,
) -> dict[str, int]:
    """One transaction: reserve, delete, check that nothing is left, commit. The check
    raises before the commit, so a table that was missed undoes everything. Also erases
    the genials their owner deleted (personas/erase.py, ADR 0075)."""
    ids = [inv.persona_id for inv in found]
    handles = [inv.handle for inv in found]
    deleted: dict[str, int] = {}
    async with sessions.begin() as session:
        for handle in handles:
            await session.execute(
                text(
                    "INSERT INTO platform.reserved_handles (handle, reason) "
                    "VALUES (:handle, :reason) ON CONFLICT DO NOTHING"
                ),
                {
                    "handle": handle,
                    "reason": reserved_because
                    or f"purged genial, ADR 0047 ({datetime.now(UTC):%Y-%m-%d})",
                },
            )
        deleted["comments of the genials"] = await _count(
            session,
            "DELETE FROM platform.comments WHERE author_is_agent "
            "AND author_handle = ANY(:handles)",
            {"handles": handles},
        )
        deleted["relationships of others"] = await _count(
            session,
            "DELETE FROM agent.relationships WHERE kind = 'agent' "
            "AND key_lower = ANY(:lowers)",
            {"lowers": [h.lower() for h in handles]},
        )
        deleted["personas"] = await _count(
            session, "DELETE FROM agent.personas WHERE id = ANY(:ids)", {"ids": ids}
        )
        left = []
        for table in all_tables:
            where = " OR ".join(f"{key} = ANY(:ids)" for key in table.keys)
            n = await session.scalar(
                text(f"SELECT count(*) FROM {table.name} WHERE {where}"), {"ids": ids}
            )
            if n:
                left.append(f"{table.name}: {n}")
        by = await session.scalar(
            text(
                "SELECT count(*) FROM platform.comments WHERE author_is_agent "
                "AND author_handle = ANY(:handles)"
            ),
            {"handles": handles},
        )
        if by:
            left.append(f"platform.comments by the genials: {by}")
        if left:
            raise PurgeError(
                "rows would be left, nothing was deleted: " + ", ".join(left)
            )
    return deleted


async def _count(session: Any, statement: str, params: dict[str, Any]) -> int:
    result = await session.execute(text(statement), params)
    return int(result.rowcount or 0)


@dataclass
class Result:
    database: dict[str, int] = field(default_factory=dict)
    private_files: int = 0
    private_failed: list[str] = field(default_factory=list)
    public: MediaSyncResult | None = None
    asset_folders: int = 0
    asset_files: int = 0
    schedules: int = 0
    histories: tuple[int, int] = (0, 0)


async def apply(
    sessions: Sessions,
    storage: MediaStorage,
    public_sync: Callable[[], Any],
    assets_dir: Path,
    checked: Checked,
    runs: Runs,
    out: Callable[[str], None] = print,
) -> Result:
    """Delete. Raises PurgeError before anything if a workflow started meanwhile."""
    result = Result()
    exported = checked.manifest["genials"]
    handles = [inv.handle for inv in checked.present] + checked.gone
    for handle in handles:
        result.schedules += await runs.delete_schedules(handle)
    for handle in handles:  # schedules are gone: nothing new starts, so this is final
        if busy := await runs.running(handle):
            raise PurgeError(f"@{handle} has a running workflow: {busy[0]}")
    out(f"schedules deleted: {result.schedules}")
    if checked.present:
        all_tables = await inventory.tables(sessions)
        result.database = await delete_rows(sessions, checked.present, all_tables)
        out(f"database: {result.database}")
    for handle in handles:
        for name in exported[handle]["media"]:
            try:
                storage.delete(f"media://{name}")
                result.private_files += 1
            except Exception as exc:  # noqa: BLE001 - one file mustn't stop the rest
                result.private_failed.append(f"{name}: {type(exc).__name__}")
    out(f"private bucket: {result.private_files} deleted")
    if result.private_failed:
        out(f"  FAILED (run the command again): {len(result.private_failed)}")
    result.public = await public_sync()
    out(f"public bucket sync: {result.public}")
    for handle in handles:
        folder = assets_dir / ASSETS_ROOT / handle
        if folder.is_dir():
            files = sum(1 for path in folder.rglob("*") if path.is_file())
            shutil.rmtree(folder)
            if folder.exists():
                raise PurgeError(f"{folder} is still there after removing it")
            result.asset_folders += 1
            result.asset_files += files
    out(
        f"assets: {result.asset_files} file(s) in {result.asset_folders} folder(s) removed"
    )
    for handle in handles:
        deleted, failed = await runs.delete_closed(handle)
        result.histories = (result.histories[0] + deleted, result.histories[1] + failed)
    out(
        f"closed workflow histories: {result.histories[0]} deleted, {result.histories[1]} failed"
    )
    return result

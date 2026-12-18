"""`uv run personas import` (dry run unless --apply), `sync`, `approve-voice`, `voices`,
`archive`/`unarchive`, and `export` and `purge` (ADR 0047).

See docs/runbooks/persona-import.md and docs/runbooks/media.md.
"""

import argparse
import asyncio
import shutil
import sys
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from genai_social.agents.llm_models import SERVICE_ROOT
from genai_social.agents.media_limits import load_video_limits
from genai_social.agents.schemas.persona import Persona
from genai_social.container import build_public_media, build_storage
from genai_social.db.engine import create_engine, create_sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.places import PostgresAgentPlaces
from genai_social.media.frames import TOOLS, file_info
from genai_social.media.http import HttpsClient
from genai_social.personas.archive import ArchiveError
from genai_social.personas.avatars import Avatars
from genai_social.personas.checks import Limits, read_folders
from genai_social.personas.drive import (
    Drive,
    DriveError,
    GoogleDrive,
    ServiceAccountToken,
)
from genai_social.personas.export import ExportError
from genai_social.personas.importer import plan_import, pr_body, repo_files, report
from genai_social.personas.inventory import InventoryError
from genai_social.personas.manifest import REPO_FOLDER
from genai_social.personas.old_runs import Runs
from genai_social.personas.purge import PurgeError
from genai_social.personas.redraw import redraw_avatars
from genai_social.personas.repo import RepoError, check_merged, open_pr, read_main
from genai_social.personas.sync import SyncError, SyncReport, sync
from genai_social.personas.voices import CannotApprove, approve_voice, list_approvals
from genai_social.places.publish import place_home
from genai_social.settings import Settings, get_settings

REPO_ROOT = SERVICE_ROOT.parents[1]


class NotReady(RuntimeError):
    pass


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="personas", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    importing = commands.add_parser(
        "import", help="check the personas in Drive; with --apply, open a PR"
    )
    importing.add_argument(
        "--apply", action="store_true", help="open a PR (the default only reports)"
    )
    importing.add_argument(
        "--confirm-rights",
        metavar="YOUR_NAME",
        help="required with --apply: confirms the rights to the images and voices",
    )
    commands.add_parser("sync", help="load the merged personas and copy their files")
    redrawing = commands.add_parser(
        "avatars", help="cut spawned genials' small pictures again, head included"
    )
    redrawing.add_argument("--apply", action="store_true", help="change them")
    approving = commands.add_parser(
        "approve-voice", help="approve the paid creation of a persona's voice"
    )
    approving.add_argument("handle")
    approving.add_argument(
        "--by", required=True, metavar="YOUR_NAME", help="who approves it"
    )
    commands.add_parser("voices", help="list the voice approvals")
    hours = commands.add_parser(
        "hours",
        help="set the active hours of spawned genials (a dry run without --apply)",
    )
    hours.add_argument("handles", nargs="+")
    hours.add_argument("--from", dest="start", type=int, default=9)
    hours.add_argument("--to", dest="end", type=int, default=23)
    hours.add_argument("--apply", action="store_true", help="change them")
    archiving = commands.add_parser(
        "archive",
        help="archive genials (reversible, nothing deleted); a dry run without --apply",
    )
    unarchiving = commands.add_parser(
        "unarchive", help="bring archived genials back; a dry run without --apply"
    )
    for command in (archiving, unarchiving):
        command.add_argument("handles", nargs="+")
        command.add_argument("--by", required=True, metavar="YOUR_NAME")
        command.add_argument("--apply", action="store_true", help="change them")
    archiving.add_argument(
        "--reason", required=True, help="why (kept with the archive)"
    )
    exporting = commands.add_parser(
        "export",
        help="write everything of some genials to a folder, with checksums "
        "(a dry run without --apply)",
    )
    exporting.add_argument("handles", nargs="+")
    exporting.add_argument("--to", required=True, type=Path, metavar="DIR")
    exporting.add_argument("--apply", action="store_true", help="write the export")
    purging = commands.add_parser(
        "purge",
        help="delete genials for good, after an export and a backup "
        "(a dry run without --apply)",
    )
    purging.add_argument("handles", nargs="+")
    purging.add_argument("--export", required=True, type=Path, metavar="DIR")
    purging.add_argument(
        "--backup", metavar="NAME", help="the backup made after the export"
    )
    purging.add_argument("--apply", action="store_true", help="delete")
    args = parser.parse_args(argv)
    if args.command == "purge" and args.apply and not args.backup:
        parser.error("--apply needs --backup NAME (see `backup.sh list`)")
    if args.command in ("archive", "unarchive") and not args.by.strip():
        parser.error("--by needs your name")
    if args.command == "archive" and not args.reason.strip():
        parser.error("--reason can't be blank")
    if args.command == "approve-voice" and not args.by.strip():
        parser.error("--by needs your name")
    applying = args.command == "import" and args.apply
    if applying and not (args.confirm_rights or "").strip():
        parser.error("--apply needs --confirm-rights YOUR_NAME")
    return args


def build_drive(settings: Settings) -> Drive:
    if settings.drive_key_file is None:
        raise NotReady("GENAI_DRIVE_KEY_FILE isn't set (see the runbook)")
    key_file = settings.drive_key_file.expanduser()
    if not key_file.is_file():
        raise NotReady(f"GENAI_DRIVE_KEY_FILE: there is no file at {key_file}")
    return GoogleDrive(HttpsClient(), ServiceAccountToken(key_file))


async def run_import(args: argparse.Namespace, settings: Settings) -> int:
    if missing := [tool for tool in TOOLS if shutil.which(tool) is None]:
        raise NotReady(f"install ffmpeg: {' and '.join(missing)} not found")
    if not settings.drive_folder_id:
        raise NotReady("GENAI_DRIVE_FOLDER_ID isn't set (see the runbook)")
    drive = build_drive(settings)
    limits = Limits(load_video_limits(), settings.daily_budget_eur)
    repo = read_main(REPO_ROOT)
    with tempfile.TemporaryDirectory(prefix="personas-") as work:
        candidates = await read_folders(
            drive, settings.drive_folder_id, Path(work), limits, file_info
        )
    plan = plan_import(candidates, repo)
    print(report(plan))
    problems = 1 if "skipped" in plan.changes else 0
    if not args.apply:
        print("\ndry run: nothing was changed. --apply opens a pull request.")
        return problems
    if not plan.to_import:
        print("\nnothing to import: no pull request.")
        return problems
    now = datetime.now(UTC)
    by = args.confirm_rights.strip()
    url = open_pr(
        REPO_ROOT,
        repo_files(plan, repo, by, now),
        pr_body(plan, by),
        f"personas/import-{now:%Y%m%d-%H%M%S}",
    )
    print(f"\nopened {url}\nreview and merge it, then run: uv run personas sync")
    return problems


async def run_sync(settings: Settings) -> int:
    drive = build_drive(settings)
    # A release image's personas are main's already (there is no checkout to compare).
    if not settings.personas_from_release:
        check_merged(REPO_ROOT)
    engine = create_engine(settings.database_url)
    result: SyncReport | None = None
    try:
        sessions = create_sessions(engine)
        repository = PostgresPersonaRepository(sessions)

        places = PostgresAgentPlaces(sessions)

        async def upsert(persona: Persona) -> None:
            try:
                await repository.upsert(persona)
            except IntegrityError:
                raise SyncError(
                    "the database refused it: is its handle used by another persona?"
                ) from None
            await place_home(places, persona)

        storage = build_storage(settings)
        avatars = Avatars(
            sessions,
            storage,
            build_public_media(settings, sessions, storage),
            settings.assets_dir,
        )
        result = await sync(
            drive,
            REPO_FOLDER,
            settings.assets_dir,
            upsert,
            await repository.all(),
            avatars.update,
        )
    except SQLAlchemyError as exc:
        raise NotReady(f"the database can't be used: {type(exc).__name__}") from None
    finally:
        await engine.dispose()
    print(result.text())
    if result.loaded:
        print(
            "for new personas, create their schedules: uv run python -m "
            "genai_social.agents.workflows.sync_schedules --apply"
        )
    return 1 if result.failed or result.missing_files else 0


async def run_avatars(args: argparse.Namespace, settings: Settings) -> int:
    engine = create_engine(settings.database_url)
    try:
        sessions = create_sessions(engine)
        storage = build_storage(settings)
        public = build_public_media(settings, sessions, storage)
        failed = await redraw_avatars(
            sessions, storage, public, apply=args.apply, say=print
        )
    except SQLAlchemyError as exc:
        raise NotReady(f"the database can't be used: {type(exc).__name__}") from None
    finally:
        await engine.dispose()
    return 1 if failed else 0


async def run_voices(args: argparse.Namespace, settings: Settings) -> int:
    # Typed by a person: never from a script, a pipe or a scheduled job.
    approving = args.command == "approve-voice"
    if approving and not sys.stdin.isatty():
        raise NotReady("run approve-voice yourself, in a terminal")
    engine = create_engine(settings.database_url)
    try:
        sessions = create_sessions(engine)
        if not approving:
            await list_approvals(sessions, print)
            return 0
        approved = await approve_voice(
            sessions,
            args.handle,
            args.by.strip(),
            settings.assets_dir,
            input,
            print,
        )
        return 0 if approved else 1
    except SQLAlchemyError as exc:
        raise NotReady(f"the database can't be used: {type(exc).__name__}") from None
    finally:
        await engine.dispose()


async def run_hours(args: argparse.Namespace, settings: Settings) -> int:
    from genai_social.personas.hours import HoursError, set_hours

    engine = create_engine(settings.database_url)
    try:
        await set_hours(
            create_sessions(engine),
            args.handles,
            args.start,
            args.end,
            apply=args.apply,
        )
        return 0
    except HoursError as exc:
        print(f"not changed: {exc}")
        return 1
    except SQLAlchemyError as exc:
        raise NotReady(f"the database can't be used: {type(exc).__name__}") from None
    finally:
        await engine.dispose()


async def run_archive(args: argparse.Namespace, settings: Settings) -> int:
    """Archive or bring back genials: the database, then their schedules (paused through
    sync_schedules, which treats an archived genial like a paused one). A dry run says
    what would change and touches nothing."""
    from genai_social.agents.workflows.sync_schedules import run as sync_schedules
    from genai_social.db.pauses import paused_personas
    from genai_social.personas.archive import (
        archived_personas,
        clear_archived,
        describe,
        set_archived,
        targets,
    )
    from genai_social.temporal_client import connect

    archiving = args.command == "archive"
    engine = create_engine(settings.database_url)
    try:
        sessions = create_sessions(engine)
        found = await targets(sessions, args.handles)
        print(
            f"{'archive' if archiving else 'unarchive'} "
            f"{len(found)} genial(s){'' if args.apply else ' (dry run)'}:"
        )
        describe(found, archiving=archiving, out=print)
        ids = {t.persona_id for t in found}
        paused = await paused_personas(sessions)
        archived = await archived_personas(sessions)
        after = (paused | archived | ids) if archiving else (paused | (archived - ids))
        personas = await PostgresPersonaRepository(sessions).all()
        if args.apply:
            if archiving:
                changed = await set_archived(
                    sessions, args.handles, args.reason, args.by
                )
            else:
                changed = await clear_archived(sessions, args.handles)
            print(f"database: {changed} genial(s) changed; nothing was deleted")
        argv = ["--apply"] if args.apply else []
        try:
            client = await connect(settings)
        except Exception:  # noqa: BLE001 - whatever stops a connection
            print(
                "schedules: Temporal can't be reached from here; run "
                "`python -m genai_social.agents.workflows.sync_schedules --apply` "
                "where it can"
            )
            return 1 if args.apply else 0
        code = await sync_schedules(
            client,
            personas,
            argv,
            enabled=settings.schedules_enabled,
            metrics_enabled=settings.metrics_schedule_enabled,
            admin_paused=after,
        )
        if not args.apply:
            print("\ndry run: nothing was changed. --apply changes them.")
        return code
    except SQLAlchemyError as exc:
        raise NotReady(f"the database can't be used: {type(exc).__name__}") from None
    finally:
        await engine.dispose()


async def _runs(settings: Settings) -> "Runs | None":
    """Temporal's side of a genial; None when it can't be reached from here."""
    from genai_social.personas.old_runs import TemporalRuns
    from genai_social.temporal_client import connect

    try:
        return TemporalRuns(await connect(settings))
    except Exception:  # noqa: BLE001 - whatever stops a connection
        return None


async def run_export(args: argparse.Namespace, settings: Settings) -> int:
    from genai_social.personas import export as exporter
    from genai_social.personas import inventory

    engine = create_engine(settings.database_url)
    try:
        sessions = create_sessions(engine)
        storage = build_storage(settings)
        found = await inventory.gather(
            sessions, args.handles, assets_dir=settings.assets_dir
        )
        runs = await _runs(settings)
        schedules = {}
        if runs is not None:
            schedules = {inv.handle: await runs.describe(inv.handle) for inv in found}
        else:
            print("Temporal can't be reached from here: schedules are not exported")
        if not args.apply:
            exporter.describe(exporter.plan(found, storage), print)
            print(f"\ndry run: nothing was written. --apply writes it to {args.to}.")
            return 0
        manifest = await exporter.export(
            sessions,
            storage,
            settings.assets_dir,
            args.handles,
            args.to,
            schedules=schedules,
        )
        files = manifest["files"]
        total = sum(f["size"] for f in files.values())
        print(
            f"exported {len(manifest['genials'])} genial(s): {len(files)} files, {total / 1e6:.1f} MB"
        )
        return 0
    except SQLAlchemyError as exc:
        raise NotReady(f"the database can't be used: {type(exc).__name__}") from None
    finally:
        await engine.dispose()


async def run_purge(args: argparse.Namespace, settings: Settings) -> int:
    from genai_social.personas import purge

    engine = create_engine(settings.database_url)
    try:
        sessions = create_sessions(engine)
        storage = build_storage(settings)
        runs = await _runs(settings)
        if args.apply and runs is None:
            raise NotReady("Temporal can't be reached from here: nothing was deleted")
        backup = args.backup or "99991231T235959Z"  # a dry run doesn't need one
        checked = await purge.check(
            sessions, args.handles, args.export, backup, runs, settings.assets_dir
        )
        print(
            f"purge {len(args.handles)} genial(s){'' if args.apply else ' (dry run)'}:"
        )
        purge.describe(checked, runs is not None)
        if not args.apply:
            print(
                "\ndry run: nothing was deleted. --apply (with --backup NAME) deletes."
            )
            return 0
        assert runs is not None
        public = build_public_media(settings, sessions, storage)
        result = await purge.apply(
            sessions, storage, public.sync, settings.assets_dir, checked, runs
        )
        failed = bool(result.private_failed) or result.histories[1] > 0
        return 1 if failed else 0
    except SQLAlchemyError as exc:
        raise NotReady(f"the database can't be used: {type(exc).__name__}") from None
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    settings = get_settings()
    try:
        if args.command == "import":
            code = asyncio.run(run_import(args, settings))
        elif args.command == "sync":
            code = asyncio.run(run_sync(settings))
        elif args.command == "avatars":
            code = asyncio.run(run_avatars(args, settings))
        elif args.command == "hours":
            code = asyncio.run(run_hours(args, settings))
        elif args.command in ("archive", "unarchive"):
            code = asyncio.run(run_archive(args, settings))
        elif args.command == "export":
            code = asyncio.run(run_export(args, settings))
        elif args.command == "purge":
            code = asyncio.run(run_purge(args, settings))
        else:
            code = asyncio.run(run_voices(args, settings))
    except (
        NotReady,
        CannotApprove,
        DriveError,
        RepoError,
        SyncError,
        ArchiveError,
        InventoryError,
        ExportError,
        PurgeError,
    ) as exc:
        sys.exit(f"error: {exc}")
    sys.exit(code)


if __name__ == "__main__":
    main()

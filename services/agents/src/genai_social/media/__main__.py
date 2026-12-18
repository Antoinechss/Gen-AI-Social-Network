"""Manage media storage: `uv run python -m genai_social.media <command>`.

  buckets                     create the two buckets if missing (for the local storage
                              server: on R2, create them by hand)
  migrate [--from DIR] [--apply]
                              upload the media made before object storage to the
                              private bucket, then publish published posts' files.
                              Dry run without --apply. Local files are never deleted.
  sync                        make the public bucket match the published posts now
  remove POST_ID --reason R   take a published post down and delete its public files
  reencode [--apply] [--limit N]
                              encode the videos that exist for phones (ADR 0057): a dry run
                              shows each one's size before and after; free, repeatable

Settings are the agents' (GENAI_DATABASE_URL, GENAI_S3_*, GENAI_MEDIA_PUBLIC_URL).
"""

import argparse
import asyncio
import logging
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from uuid import UUID

from genai_social.admin.moderation import ModerationError
from genai_social.agents.reasoning.ports import MediaSyncResult
from genai_social.container import build_public_media, build_storage, build_takedowns
from genai_social.db.engine import create_engine, create_sessions
from genai_social.media.migration import migrate
from genai_social.media.s3 import S3MediaStorage, StorageUnavailable, create_buckets
from genai_social.settings import BackendNotReady, Settings

EXIT_FAILED = 1
EXIT_USAGE = 2


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="genai_social.media",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("buckets")
    upload = commands.add_parser("migrate")
    upload.add_argument("--from", dest="folder", type=Path)
    upload.add_argument("--apply", action="store_true", help="upload the files")
    commands.add_parser("sync")
    again = commands.add_parser("reencode")
    again.add_argument("--apply", action="store_true", help="encode and replace them")
    again.add_argument("--limit", type=int, help="at most this many videos")
    remove = commands.add_parser("remove")
    remove.add_argument("post_id", type=UUID)
    remove.add_argument("--reason", required=True)
    return parser.parse_args(argv)


def _report(result: MediaSyncResult, out: Callable[[str], None]) -> int:
    out(
        f"public media: {result.published} published, {result.removed} removed, "
        f"{result.failed} failed"
    )
    return EXIT_FAILED if result.failed else 0


async def run(
    settings: Settings, argv: Sequence[str], out: Callable[[str], None] = print
) -> int:
    args = parse_args(argv)
    if settings.media_storage != "s3":
        out("these commands need GENAI_MEDIA_STORAGE=s3")
        return EXIT_USAGE
    settings.check_credentials()
    storage = build_storage(settings)
    assert isinstance(storage, S3MediaStorage)  # s3, checked above
    if args.command == "buckets":
        names = (settings.s3_private_bucket, settings.s3_public_bucket)
        for name in await asyncio.to_thread(create_buckets, storage, names):
            out(f"created bucket {name}")
        return 0
    engine = create_engine(settings.database_url)
    try:
        sessions = create_sessions(engine)
        public = build_public_media(settings, sessions, storage)
        if args.command == "migrate":
            folder = args.folder or settings.media_dir
            moved = await asyncio.to_thread(
                migrate, folder, storage, apply=args.apply, out=out
            )
            out(
                f"{moved.uploaded} {'uploaded' if args.apply else 'to upload'}, "
                f"{moved.already_there} already stored, {moved.conflicts} conflicts"
            )
            if not args.apply:
                out("dry run: nothing was uploaded; re-run with --apply")
                return 0
            status = _report(await public.sync(), out)
            return EXIT_FAILED if moved.conflicts else status
        if args.command == "reencode":
            from genai_social.media.reencode import reencode

            return await reencode(
                sessions, storage, public, apply=args.apply, limit=args.limit, say=out
            )
        if args.command == "remove":
            takedowns = build_takedowns(settings, sessions, storage)
            try:
                cleanup = await takedowns.take_down(
                    args.post_id, args.reason, "command line"
                )
            except ModerationError as exc:
                out(f"not removed: {exc}")
                return EXIT_FAILED
            out(f"post {args.post_id} isn't published")
            if not cleanup.done:
                out(f"not finished: {cleanup.left}. Run it again.")
                return EXIT_FAILED
            out("its public files are deleted and the agent remembers the removal")
            return 0
        return _report(await public.sync(), out)
    finally:
        await engine.dispose()


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    try:
        return asyncio.run(run(Settings(), sys.argv[1:]))
    except (StorageUnavailable, FileNotFoundError, BackendNotReady) as exc:
        print(f"failed: {exc}", file=sys.stderr)
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())

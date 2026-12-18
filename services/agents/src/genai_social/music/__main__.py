"""The music bank's commands: `uv run python -m genai_social.music <command>` (ADR 0057).

import FOLDER [--apply] [--energy NAME=LEVEL ...]
                          read the mood folders ("1 party", "2 sunny", ...) of FOLDER, say
                          what each file is (tempo, loudness, strong sections, energy) and which
                          are refused and why. Imports only with --apply. --energy sets one
                          file's energy (calm, medium or high) instead of the measured one, also
                          for a file already in the bank. Free, and local: the tracks go to
                          private storage and never anywhere else.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

from genai_social.container import build_storage
from genai_social.db.engine import create_engine, create_sessions
from genai_social.db.music_bank import PostgresBankStore
from genai_social.music.bank_import import run_import
from genai_social.music.config import music_config
from genai_social.settings import get_settings


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="genai_social.music",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    importing = commands.add_parser("import")
    importing.add_argument("folder", type=Path)
    importing.add_argument("--apply", action="store_true", help="import the new files")
    importing.add_argument(
        "--energy",
        action="append",
        default=[],
        metavar="NAME=LEVEL",
        help="the energy of one file (calm, medium or high), instead of the measured one",
    )
    previewing = commands.add_parser("preview")
    previewing.add_argument("video", type=Path)
    previewing.add_argument("--track", type=Path)
    previewing.add_argument("--folder", type=Path)
    previewing.add_argument("--mood")
    previewing.add_argument("--out", type=Path)
    return parser.parse_args(argv)


def _override(text: str) -> tuple[str, str]:
    name, _, level = text.rpartition("=")
    return name.strip(), level.strip().lower()


async def _import(args: argparse.Namespace) -> int:
    settings = get_settings()
    engine = create_engine(settings.database_url)
    try:
        return await run_import(
            args.folder,
            music_config().bank,
            build_storage(settings),
            PostgresBankStore(create_sessions(engine)),
            apply=args.apply,
            energies=dict(_override(e) for e in args.energy),
        )
    finally:
        await engine.dispose()


def _preview(args: argparse.Namespace) -> int:
    from genai_social.music import bank
    from genai_social.music.audio import AudioError
    from genai_social.music.preview import find_track, preview

    config = music_config().bank
    try:
        if args.track is None and not (args.folder and args.mood):
            print("give --track FILE, or --folder DIR with --mood")
            return 2
        track = args.track or find_track(args.folder, args.mood, config)
        out = args.out or args.video.with_name(f"{args.video.stem}-music-preview.mp4")
        if out.resolve() == args.video.resolve():
            print("--out must not be the video itself")
            return 2
        return 0 if preview(args.video, track, out, config).ok else 1
    except (bank.Refused, AudioError) as exc:
        print(f"can't preview: {exc}")
        return 1


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    sys.exit(
        _preview(args) if args.command == "preview" else asyncio.run(_import(args))
    )


if __name__ == "__main__":
    main()

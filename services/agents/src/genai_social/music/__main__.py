"""The music bank's commands: `uv run python -m genai_social.music <command>` (ADR 0057).

import FOLDER [--apply]   read the mood folders ("1 party", "2 sunny", ...) of FOLDER, say
                          what each file is (tempo, loudness, strong sections) and which are
                          refused and why. Imports only with --apply. Free, and local: the
                          tracks go to private storage and never anywhere else.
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
    return parser.parse_args(argv)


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
        )
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    sys.exit(asyncio.run(_import(args)))


if __name__ == "__main__":
    main()

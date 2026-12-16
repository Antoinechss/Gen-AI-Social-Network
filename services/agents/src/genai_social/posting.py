"""The genials whose posts are stopped after too many dropped in a row, from a terminal (the
owner's own tool; free, no model):

    python -m genai_social.posting status             # who is stopped, and since when
    python -m genai_social.posting resume <handle>    # let it post again

Resuming only lifts the stop: drops before now no longer count, and the next post starts as
usual (inside the genial's active hours)."""

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from genai_social.db.engine import create_engine, create_sessions
from genai_social.db.post_stops import PostgresPostStops
from genai_social.settings import get_settings


async def run(
    stops: PostgresPostStops,
    argv: Sequence[str],
    out: Callable[[str], None] = print,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    parser = argparse.ArgumentParser(prog="posting", description=__doc__)
    parser.add_argument("action", choices=("status", "resume"))
    parser.add_argument("handle", nargs="?")
    args = parser.parse_args(argv)
    if args.action == "status":
        found = await stops.stopped()
        for _, handle, since in found:
            out(f"@{handle}: posts stopped since {since:%Y-%m-%d %H:%M} UTC")
        if not found:
            out("no genial's posts are stopped")
        return 0
    if not args.handle:
        out("resume takes a handle")
        return 2
    handle = args.handle.removeprefix("@")
    if not await stops.resume(handle, now()):
        out(f"@{handle}'s posts are not stopped")
        return 1
    out(f"@{handle} can post again")
    return 0


async def main() -> int:
    engine = create_engine(get_settings().database_url)
    try:
        return await run(PostgresPostStops(create_sessions(engine)), sys.argv[1:])
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

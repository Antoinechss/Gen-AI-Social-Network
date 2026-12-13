"""The spawns kill switch from a terminal: `python -m genai_social.spawn.switch status`, or
`on|off --reason "why" --by "your name"` (the Spawns page of the admin tool does the same).

While it is off the API refuses a new spawn, the dispatcher starts nothing, and a phase that
is running stops at its next paid call and goes on when it is on again. It starts off
(migration 0039): turning it on lets spawning cost money."""

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence

from genai_social.db.engine import create_engine, create_sessions
from genai_social.db.spawn_queue import SpawnQueue
from genai_social.settings import get_settings


async def run(
    queue: SpawnQueue, argv: Sequence[str], out: Callable[[str], None] = print
) -> int:
    parser = argparse.ArgumentParser(prog="spawn.switch", description=__doc__)
    parser.add_argument("action", choices=("status", "on", "off"))
    parser.add_argument("--reason", default="")
    parser.add_argument("--by", default="")
    args = parser.parse_args(argv)
    if args.action != "status":
        if not args.reason.strip() or not args.by.strip():
            out("--reason and --by are required")
            return 2
        await queue.set_switch(args.action == "on", reason=args.reason, by=args.by)
    enabled, changed_at = await queue.switched()
    out(
        f"spawns: {'on' if enabled else 'off'}"
        + (f" (since {changed_at})" if changed_at else "")
    )
    return 0


async def main() -> int:
    engine = create_engine(get_settings().database_url)
    try:
        return await run(SpawnQueue(create_sessions(engine)), sys.argv[1:])
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

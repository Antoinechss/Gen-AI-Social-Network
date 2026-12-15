"""New voices for a spawn that waits for its pick, from a terminal (the owner's own tool): what
`POST /spawn/genials/{id}/voices` does for the person, with the estimate first.

    python -m genai_social.spawn.redo_voices <spawn id>          # the estimate, nothing is queued
    python -m genai_social.spawn.redo_voices <spawn id> --go     # queue it

Nothing is paid here: `--go` only queues the `voices` phase. The worker makes the call when the
spawns switch is on (and the spawn's cap and the pool's day allow it), exactly as for the
person's button: one use of the spawn's `voice_tries_left`, and the same line for every sample
(written once, for a spawn that has none yet). The spawn goes back to `looks_ready` when it is done."""

import argparse
import asyncio
import sys
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from uuid import UUID

from genai_social.db.engine import create_engine, create_sessions
from genai_social.db.spawn_queue import SpawnQueue
from genai_social.settings import Settings, get_settings
from genai_social.spawn.config import SpawnConfig, load_spawn_config
from genai_social.spawn.estimate import estimate, total
from genai_social.spawn.pg_store import PostgresSpawnStore
from genai_social.spawn.run import NoSuchRun, SpawnRun

WHY = {
    "not_ready": "the spawn is not waiting for its pick (status looks_ready)",
    "expired": "the spawn expired",
    "no_tries_left": "no new voices left for this spawn",
}


async def run(
    queue: SpawnQueue,
    load: Callable[[str], Awaitable[SpawnRun]],
    settings: Settings,
    config: SpawnConfig,
    argv: Sequence[str],
    out: Callable[[str], None] = print,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    parser = argparse.ArgumentParser(prog="spawn.redo_voices", description=__doc__)
    parser.add_argument("spawn_id", type=UUID)
    parser.add_argument(
        "--go", action="store_true", help="queue it (nothing is paid here)"
    )
    args = parser.parse_args(argv)
    try:
        spawn = await load(str(args.spawn_id))
    except NoSuchRun:
        out("no such spawn")
        return 1
    lines = estimate("voices", spawn, config, settings)
    out(f"New voices for {spawn.form.name} ({args.spawn_id}), worst case:")
    for line in lines:
        out(
            f"  {line.model}: {line.count} call(s) x USD {line.each_usd:.4f} = "
            f"USD {line.total_usd:.4f}  ({line.what})"
        )
    out(f"  estimated total: USD {total(lines):.4f} (on the spawn's own cap)")
    if not args.go:
        out("Nothing was queued. Add --go to queue it.")
        return 0
    result = await queue.request_voices(args.spawn_id, now())
    if result != "queued":
        out(f"not queued: {WHY[result]}")
        return 1
    out("queued: the worker makes the voices when the spawns switch is on")
    return 0


async def main() -> int:
    settings = get_settings()
    engine = create_engine(settings.database_url)
    try:
        sessions = create_sessions(engine)
        store = PostgresSpawnStore(sessions, settings.spawn_dir)
        return await run(
            SpawnQueue(sessions),
            store.load,
            settings,
            load_spawn_config(),
            sys.argv[1:],
        )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

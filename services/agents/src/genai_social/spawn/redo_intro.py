"""Resume a genial's intro from the video that was already paid for, from a terminal (the owner's
own tool). When the intro could not be finished after Kling made the video (the music, say), the
genial stays hidden with no intro and nothing queued (`spawn/phases.py`); this shows what was paid
and whether the video is stored, and with `--go` queues the intro phase again:

    python -m genai_social.spawn.redo_intro <spawn id>          # what was paid, what is stored
    python -m genai_social.spawn.redo_intro <spawn id> --go     # queue it

The phase continues the saved video job (a job that is stored is never sent again, so Kling is
not paid again), puts music under it or, if the music fails, publishes it without, and sends it
to the owner's review. The worker does it when the spawns switch is on. Nothing is paid here."""

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select

from genai_social.db.agent_tables import CostEventRow
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.db.spawn_queue import SpawnQueue
from genai_social.db.spawn_tables import SpawnJobRow, SpawnRow
from genai_social.media.storage import MediaStorage, NotOurMedia
from genai_social.settings import get_settings


async def run(
    sessions: Sessions,
    storage: MediaStorage,
    argv: Sequence[str],
    out: Callable[[str], None] = print,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    parser = argparse.ArgumentParser(prog="spawn.redo_intro", description=__doc__)
    parser.add_argument("spawn_id", type=UUID)
    parser.add_argument("--go", action="store_true", help="queue the intro again")
    args = parser.parse_args(argv)
    async with sessions() as session:
        row = await session.get(SpawnRow, args.spawn_id)
        if row is None:
            out("no such spawn")
            return 1
        paid = (
            await session.execute(
                select(
                    CostEventRow.step,
                    CostEventRow.model,
                    func.count(),
                    func.coalesce(func.sum(CostEventRow.cost_usd), 0),
                )
                .where(CostEventRow.spawn_id == args.spawn_id)
                .group_by(CostEventRow.step, CostEventRow.model)
                .order_by(CostEventRow.step)
            )
        ).all()
        videos = list(
            await session.scalars(
                select(SpawnJobRow)
                .where(
                    SpawnJobRow.spawn_id == args.spawn_id, SpawnJobRow.kind == "video"
                )
                .order_by(SpawnJobRow.started_at)
            )
        )
    out(
        f"{row.name} ({args.spawn_id}): status {row.status}, intro {row.intro_status}, "
        f"ticket {row.ticket}, failure {row.failure_reason}"
    )
    out("Paid so far (the cost ledger):")
    for step, model, calls, usd in paid:
        out(f"  {step:<14} {model:<48} {calls} call(s)  USD {Decimal(usd):.4f}")
    out(f"  total USD {sum((Decimal(p[3]) for p in paid), Decimal(0)):.4f}")
    stored = [v for v in videos if v.status == "stored" and v.media_uri]
    for video in videos:
        out(f"Intro video job: {video.status}, {video.media_uri or 'no file'}")
    if not stored:
        out(
            "No stored intro video: it would have to be made again (a paid call). Not queued."
        )
        return 1
    try:
        storage.path(stored[-1].media_uri or "")
    except NotOurMedia:
        out("The stored video's file is not in our storage. Not queued.")
        return 1
    out("The video without music is stored: resuming it does not send Kling again.")
    out("  On --go, only the music can cost: USD 0.15 if the pool needs a new track.")
    if not args.go:
        out("Nothing was queued. Add --go to queue it.")
        return 0
    result = await SpawnQueue(sessions).retry_intro(args.spawn_id, now())
    if result != "queued":
        out(
            "not queued: the intro is not waiting for a retry (status spawned, intro pending)"
        )
        return 1
    out("queued: the worker finishes the intro when the spawns switch is on")
    return 0


async def main() -> int:
    from genai_social.container import build_storage

    settings = get_settings()
    engine = create_engine(settings.database_url)
    try:
        return await run(create_sessions(engine), build_storage(settings), sys.argv[1:])
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

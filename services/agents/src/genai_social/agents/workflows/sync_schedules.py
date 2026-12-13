"""Sync Temporal Schedules: every persona's, and the platform metrics one.

Usage: uv run python -m genai_social.agents.workflows.sync_schedules [--apply] [--prune] [--force]

Personas are read from Postgres (GENAI_DATABASE_URL). Unless
GENAI_SCHEDULES_ENABLED=true, every persona's schedules are created or updated paused.
An agent the admin paused, or that was archived, stays paused.
The metrics schedule runs unless GENAI_METRICS_SCHEDULE_ENABLED=false.

Dry run by default: prints the planned creates/updates/pauses/deletes and changes
nothing. Orphaned schedules are deleted only with --prune, and pruning is refused
if the repository returned zero personas or more than 20% of the existing persona
schedules would be deleted, unless --force.
"""

import argparse
import asyncio
import logging
import sys
from collections.abc import Callable, Collection, Iterable, Sequence
from uuid import UUID

from temporalio.client import Client

from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.schedules import (
    DISABLED_NOTE,
    METRICS_DISABLED_NOTE,
    PruneRefused,
    apply_sync,
    check_prune,
    plan_sync,
)
from genai_social.container import open_deps
from genai_social.db.engine import create_engine, create_sessions
from genai_social.db.entitlements import PostgresEntitlements
from genai_social.db.pauses import paused_personas
from genai_social.personas.archive import archived_personas
from genai_social.settings import get_settings
from genai_social.temporal_client import connect

EXIT_REFUSED = 2


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="sync_schedules", description=__doc__)
    parser.add_argument("--apply", action="store_true", help="execute the plan")
    parser.add_argument(
        "--prune", action="store_true", help="delete orphaned schedules"
    )
    parser.add_argument("--force", action="store_true", help="bypass the prune guards")
    return parser.parse_args(argv)


async def run(
    client: Client,
    personas: Iterable[Persona],
    argv: Sequence[str],
    out: Callable[[str], None] = print,
    *,
    enabled: bool = True,
    metrics_enabled: bool = True,
    admin_paused: Collection[UUID] = (),
    entitled: Collection[UUID] = (),
) -> int:
    """Plan, print, guard and (with --apply) execute. Returns the exit code.

    With enabled=False (GENAI_SCHEDULES_ENABLED unset or false in the CLI) every
    persona's schedules are created or updated paused, and with metrics_enabled=False
    (GENAI_METRICS_SCHEDULE_ENABLED=false) the metrics one. The output says so.
    """
    args = parse_args(argv)
    if not enabled:
        out(
            f"{DISABLED_NOTE}: they are created or updated paused; "
            f"set GENAI_SCHEDULES_ENABLED=true to let them run"
        )
    if not metrics_enabled:
        out(f"{METRICS_DISABLED_NOTE}: it is created or updated paused")
    plan = await plan_sync(
        client,
        personas,
        prune=args.prune,
        enabled=enabled,
        metrics_enabled=metrics_enabled,
        admin_paused=admin_paused,
        entitled=entitled,
    )
    if admin_paused:
        out(f"{len(admin_paused)} agent(s) paused by the admin stay paused")
    for action in plan.actions:
        out(str(action))
    if plan.orphans and not args.prune:
        out(
            f"kept {len(plan.orphans)} orphaned schedule(s); pass --prune to delete them"
        )

    try:
        check_prune(plan, force=args.force)
    except PruneRefused as exc:
        out(f"refused: {exc}")
        return EXIT_REFUSED

    if not args.apply:
        out(f"dry run: {len(plan.actions)} change(s) planned; re-run with --apply")
        return 0
    await apply_sync(client, plan)
    out(f"applied {len(plan.actions)} change(s)")
    return 0


async def main() -> int:
    logging.basicConfig(level=logging.INFO)
    client = await connect()
    async with open_deps() as deps:
        personas = await deps.personas.all()
    settings = get_settings()
    engine = create_engine(settings.database_url)
    try:
        sessions = create_sessions(engine)
        # An archived genial's schedules stay paused, like an admin pause's.
        admin_paused = await paused_personas(sessions) | await archived_personas(
            sessions
        )
        # A spawned genial's posts follow its entitlements: it gets no post schedule.
        entitled = await PostgresEntitlements(sessions).spawned()
    finally:
        await engine.dispose()
    return await run(
        client,
        personas,
        sys.argv[1:],
        enabled=settings.schedules_enabled,
        metrics_enabled=settings.metrics_schedule_enabled,
        admin_paused=admin_paused,
        entitled=entitled,
    )


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

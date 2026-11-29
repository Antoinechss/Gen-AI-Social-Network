"""Sync Temporal Schedules: every persona's, and the platform metrics one.

Usage: uv run python -m genai_social.agents.workflows.sync_schedules [--apply] [--prune] [--force]

Personas are read from Postgres (GENAI_DATABASE_URL). Unless
GENAI_SCHEDULES_ENABLED=true, every schedule is created or updated paused.

Dry run by default: prints the planned creates/updates/pauses/deletes and changes
nothing. Orphaned schedules are deleted only with --prune, and pruning is refused
if the repository returned zero personas or more than 20% of the existing persona
schedules would be deleted, unless --force.
"""

import argparse
import asyncio
import logging
import sys
from collections.abc import Callable, Iterable, Sequence

from temporalio.client import Client

from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.schedules import (
    DISABLED_NOTE,
    PruneRefused,
    apply_sync,
    check_prune,
    plan_sync,
)
from genai_social.agents.workflows.worker import connect
from genai_social.container import open_deps
from genai_social.settings import get_settings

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
) -> int:
    """Plan, print, guard and (with --apply) execute. Returns the exit code.

    With enabled=False (GENAI_SCHEDULES_ENABLED unset or false in the CLI) every
    schedule is created or updated paused, and the output says so.
    """
    args = parse_args(argv)
    if not enabled:
        out(
            f"{DISABLED_NOTE}: schedules are created or updated paused; "
            f"set GENAI_SCHEDULES_ENABLED=true to let them run"
        )
    plan = await plan_sync(client, personas, prune=args.prune, enabled=enabled)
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
    enabled = get_settings().schedules_enabled
    return await run(client, personas, sys.argv[1:], enabled=enabled)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

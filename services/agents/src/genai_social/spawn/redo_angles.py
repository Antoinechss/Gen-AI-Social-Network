"""Draw only some angles of a genial that exists again, from a terminal (the owner's own tool, run
on the server). For a genial whose Side and Full length came back as copies of its front:

    python -m genai_social.spawn.redo_angles <handle> --only side,front_full              # the estimate
    python -m genai_social.spawn.redo_angles <handle> --only side,front_full --go --max-usd 0.40

Nothing is sent without `--go` and a cap (the spend gate refuses above it); the worst case is printed
first, and nothing is sent if it exceeds the cap. Each angle is drawn with the stronger prompts of
config/spawn.toml, measured against the front (`spawn/apart.py`), and drawn once more by itself if it
is still a copy (inside the spawn's own cap). Then, for each new picture:

- the app's picture (`platform.genial_pictures`) points to it, so the owner sees it;
- the persona's reference file (`assets/personas/<handle>/<name>.png` in the persona's assets folder,
  which the worker's media client reads FIRST, before the run's folder) is replaced, so the next video
  uses it;
- the old pictures and files are KEPT (the old file is renamed `<name>.replaced-N.png`, the old
  picture stays in storage and in the run's `angles_replaced`).

The dry run (no `--go`) checks first that every reference file opens, the way a paid call opens it, and
that the folder takes a file. An expected failure is one line that says whether anything was paid.
"""

import argparse
import asyncio
import sys
from collections.abc import Awaitable, Callable, Sequence
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, update

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import BudgetExceeded, TransientError
from genai_social.db.agent_tables import PersonaRow
from genai_social.db.platform_tables import GenialPictureRow
from genai_social.db.spawn_tables import SpawnRow
from genai_social.settings import Settings, get_settings
from genai_social.spawn.config import SpawnConfig
from genai_social.spawn.estimate import estimate, total
from genai_social.spawn.importing import ANGLE_LABELS
from genai_social.spawn.pipeline import LooksFailed, Spawner, StepError
from genai_social.spawn.run import NoSuchRun, SpawnRun


async def run(
    find: Callable[[str], Awaitable[UUID | None]],
    load: Callable[[str], Awaitable[SpawnRun]],
    spawner_for: Callable[[], Spawner],
    relink: Callable[[UUID, str, str], Awaitable[None]],
    settings: Settings,
    config: SpawnConfig,
    argv: Sequence[str],
    out: Callable[[str], None] = print,
    paid: Callable[[], tuple[int, Decimal]] = lambda: (0, Decimal(0)),
) -> int:
    """`paid`: how many paid calls the spend gate admitted so far, and their worst case."""
    parser = argparse.ArgumentParser(prog="spawn.redo_angles", description=__doc__)
    parser.add_argument("handle", help="the genial's handle, without @")
    parser.add_argument(
        "--only", required=True, help="angle names, e.g. side,front_full"
    )
    parser.add_argument("--go", action="store_true", help="send the paid calls")
    parser.add_argument("--max-usd", type=Decimal, default=None, help="the spend cap")
    args = parser.parse_args(argv)
    names = [n.strip() for n in args.only.split(",") if n.strip()]
    spawn_id = await find(args.handle.removeprefix("@"))
    if spawn_id is None:
        out("no spawned genial with that handle")
        return 1
    try:
        spawn = await load(str(spawn_id))
    except NoSuchRun:
        out("that spawn has no saved state")
        return 1
    have = {a.name: a for a in spawn.angles}
    if not names or any(n not in have for n in names):
        out(f"--only takes angle names this genial has: {', '.join(have)}")
        return 2
    lines = estimate("angles", spawn, config, settings, angle_count=len(names))
    out(f"Draw again: {', '.join(names)} (@{spawn.persona.core.handle}), worst case:")
    for line in lines:
        out(
            f"  {line.model}: {line.count} call(s) x USD {line.each_usd:.4f} = "
            f"USD {line.total_usd:.4f}  ({line.what})"
        )
    worst = total(lines)
    out(f"  worst case total: USD {worst:.4f}")
    for name in names:
        angle = have[name]
        measured = "" if angle.apart is None else f", {angle.apart} from the front"
        out(f"  now: {name}{measured}{' (too close)' if angle.too_close else ''}")
    # Before --go is offered: every reference file opens (the way a paid call opens it), and the
    # folder the new pictures go to takes a file. Nothing is sent or changed here.
    spawner = spawner_for()
    if problems := spawner.preflight(spawn, names):
        out(
            f"Not ready, nothing was paid and nothing was changed: {'; '.join(problems)}"
        )
        return 1
    out(
        f"  checked: the {len(spawn.persona.module.reference_images)} reference files open "
        "and the folder they are put in takes a file"
    )
    if not args.go:
        out("Nothing was sent. Add --go and --max-usd to draw them.")
        return 0
    if args.max_usd is None:
        out("--max-usd is required")
        return 2
    if worst > args.max_usd:
        out(f"the worst case exceeds the cap USD {args.max_usd}: nothing was sent")
        return 2
    try:
        made, failure = await spawner.redraw_angles(spawn, names)
    except (StepError, StepFailed, LooksFailed, BudgetExceeded, TransientError) as exc:
        out(f"Failed: {exc}. {_paid(*paid())} Nothing was changed.")
        return 1
    handle = spawn.persona.core.handle
    for angle in made:
        label = ANGLE_LABELS.get(angle.name, angle.name.replace("_", " ").capitalize())
        await relink(spawn.persona.core.id, label[:40], angle.media_uri)
        verdict = "STILL TOO CLOSE (kept, flagged)" if angle.too_close else "different"
        out(f"  {angle.name}: {angle.apart} from the front: {verdict}")
    if failure is not None:
        left = [n for n in names if n not in {a.name for a in made}]
        out(
            f"Failed for {', '.join(left)}: {failure}. {_paid(*paid())} "
            f"Replaced: {', '.join(a.name for a in made) or 'nothing'}; the others are unchanged."
        )
        return 1
    out(
        f"Done (@{handle}). The app's pictures and the reference files point to the new ones; "
        "the old ones are kept. The next video uses them."
    )
    return 0


def _paid(calls: int, worst: Decimal) -> str:
    if calls == 0:
        return "No paid call was sent."
    return f"{calls} paid call(s) were sent (at most USD {worst:.4f}): see the cost ledger."


async def main() -> int:
    from genai_social.llm.gate import SpendGate
    from genai_social.spawn.server import open_spawn_runtime

    settings = get_settings()
    early = argparse.ArgumentParser(add_help=False)
    early.add_argument("--max-usd", type=Decimal, default=Decimal(0))
    gate = SpendGate(early.parse_known_args(sys.argv[1:])[0].max_usd, out=print)
    async with open_spawn_runtime(settings, gate=gate) as runtime:
        sessions = runtime.sessions

        def spawner() -> Spawner:
            return runtime.build_spawner(UUID(int=0))  # the same spawner for any spawn

        async def find(handle: str) -> UUID | None:
            async with sessions() as session:
                return await session.scalar(
                    select(SpawnRow.id)
                    .join(PersonaRow, PersonaRow.id == SpawnRow.persona_id)
                    .where(PersonaRow.handle == handle)
                    .order_by(SpawnRow.created_at.desc())
                    .limit(1)
                )

        async def relink(persona_id: UUID, label: str, uri: str) -> None:
            async with sessions.begin() as session:
                await session.execute(
                    update(GenialPictureRow)
                    .where(
                        GenialPictureRow.persona_id == persona_id,
                        GenialPictureRow.label == label,
                    )
                    .values(media_uri=uri)
                )

        return await run(
            find,
            lambda run_id: spawner().store.load(run_id),
            spawner,
            relink,
            settings,
            runtime.config,
            sys.argv[1:],
            paid=lambda: (gate.calls, gate.total_usd),
        )


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

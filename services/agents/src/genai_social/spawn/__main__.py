"""Spawn a cartoon genial from a few sentences: `uv run spawn <command>`.

  new FORM.json            check the form (moderation, fails closed) and write the
                           persona file; FORM.json has name, age, gender, look, personality, voice,
                           story, city and confirmed
  looks [--redo]           three options of the look, front view
  pick N                   keep option N
  angles                   the reference set of the picked look
  voices                   make the voice samples (eleven-v3, one call) to pick from
  pick-voice N             the spawner's choice: sample N becomes the voice clip
  voice CLIP               attach a 5 to 30 s mp3 or wav as the voice
  approve-voice --by NAME  the owner's approval to create the provider's voice from it
  intro [--silent] [--plan F]  the 15 s intro video (the model's shots, or yours in F)
  show                     the state of the run
  report                   a page of every step with its cost (report/index.html)

Every command takes --run ID (the latest run by default). With fake backends nothing is
paid. With a paid backend in the settings, every command that pays needs --paid.
See docs/runbooks/spawn.md.
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import cast

from pydantic import ValidationError

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import BudgetExceeded, TransientError
from genai_social.personas.voices import CannotApprove, voice_price
from genai_social.settings import BackendNotReady, MissingCredentials, Settings
from genai_social.spawn.build import NotAllowed, open_spawner
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.estimate import PAYING, estimate, render
from genai_social.spawn.form import SpawnForm
from genai_social.spawn.intake import Refused
from genai_social.spawn.intro import IntroPlan
from genai_social.spawn.jobs import approve_voice
from genai_social.spawn.pipeline import Spawner, StepError
from genai_social.spawn.report import write_report
from genai_social.spawn.run import NoSuchRun, RunStore, SpawnRun
from genai_social.spawn.style import StyleNotReady

EXIT_FAILED = 1
EXIT_USAGE = 2
PROVIDER = "fal"
AGAIN = (
    "pay for a new try of the work whose last job failed or may have been billed "
    "(without it, a step that is run again continues its jobs and never sends one twice)"
)


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="spawn", description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--run", help="a run id (default: the latest)")
    parser.add_argument("--paid", action="store_true", help="allow paid backends")
    parser.add_argument(
        "--max-usd",
        type=Decimal,
        help="the most this run may spend: every paid call is logged and refused above "
        "it. Without it, a command that pays prints its estimate and stops",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser("new")
    new.add_argument("form", type=Path)
    looks = commands.add_parser("looks")
    looks.add_argument("--redo", action="store_true", help="make all three again")
    looks.add_argument("--again", action="store_true", help=AGAIN)
    pick = commands.add_parser("pick")
    pick.add_argument("number", type=int)
    angles = commands.add_parser("angles")
    angles.add_argument("--again", action="store_true", help=AGAIN)
    voices = commands.add_parser("voices")
    voices.add_argument("--again", action="store_true", help="a new call, paid again")
    pick_voice = commands.add_parser("pick-voice")
    pick_voice.add_argument("number", type=int)
    voice = commands.add_parser("voice")
    voice.add_argument("clip", type=Path)
    voice.add_argument("--source", default="a clip given by the owner")
    approve = commands.add_parser("approve-voice")
    approve.add_argument("--by", required=True)
    intro = commands.add_parser("intro")
    intro.add_argument("--silent", action="store_true")
    intro.add_argument(
        "--plan",
        type=Path,
        help="the shots, as JSON (setting, shots), instead of the model's",
    )
    intro.add_argument("--again", action="store_true", help=AGAIN)
    commands.add_parser("show")
    commands.add_parser("report")
    return parser.parse_args(argv)


def describe(run: SpawnRun, out: Callable[[str], None]) -> None:
    core = run.persona.core
    out(f"run {run.run_id}: {core.display_name} (@{core.handle})")
    out(f"  looks: {len(run.looks)}/3, picked: {run.picked or 'none'}")
    out(
        f"  angles: {len(run.angles)}, voice samples: {len(run.voice_options)}, "
        f"voice: {'yes' if run.voice else 'no'}"
    )
    out(f"  intro: {'made' if run.intro else 'not yet'}")
    for stage in dict.fromkeys(c.stage for c in run.costs):
        out(f"  cost, {stage}: USD {run.cost_of(stage):.4f}")
    out(f"  cost, total: USD {run.total_usd:.4f}")


def load_plan(path: Path | None) -> IntroPlan | None:
    if path is None:
        return None
    return IntroPlan.model_validate(json.loads(path.read_text("utf-8")))


def load_form(path: Path) -> SpawnForm:
    return SpawnForm.model_validate(json.loads(path.read_text("utf-8")))


async def run_command(
    settings: Settings,
    args: argparse.Namespace,
    out: Callable[[str], None],
    confirm: Callable[[str], str] = input,
    interactive: Callable[[], bool] = sys.stdin.isatty,
) -> int:
    if (code := await preview(settings, args, out)) is not None:
        return code
    async with open_spawner(
        settings, paid=args.paid, max_usd=args.max_usd, out=out
    ) as spawner:
        return await dispatch(spawner, settings, args, out, confirm, interactive)


async def preview(
    settings: Settings, args: argparse.Namespace, out: Callable[[str], None]
) -> int | None:
    """A command that would pay, without --max-usd: print what it would call and what it
    would cost (model, number of calls, USD), send nothing, and stop. None: go on."""
    if args.command not in PAYING or args.max_usd is not None:
        return None
    if settings.llm_backend != "litellm" and settings.media_backend == "fake":
        return None  # nothing here is paid
    if not args.paid:
        raise NotAllowed(
            "the settings use a paid backend: add --paid to say you mean it"
        )
    store = RunStore(settings.spawn_dir)
    run = (
        None if args.command == "new" else await store.load(args.run or store.latest())
    )
    lines = estimate(
        args.command,
        run,
        load_spawn_config(),
        settings,
        redo=getattr(args, "redo", False),
        silent=getattr(args, "silent", False),
        plan_given=getattr(args, "plan", None) is not None,
    )
    if not lines:
        return None
    render(lines, out)
    return EXIT_USAGE


async def dispatch(
    spawner: Spawner,
    settings: Settings,
    args: argparse.Namespace,
    out: Callable[[str], None],
    confirm: Callable[[str], str],
    interactive: Callable[[], bool],
) -> int:
    command = args.command
    store = cast(RunStore, spawner.store)  # the CLI's is always the files'
    if command == "new":
        run = await spawner.new(load_form(args.form))
        out(f"run {run.run_id}: wrote @{run.persona.core.handle}'s persona file")
        out(f"next: spawn looks   (cost so far USD {run.total_usd:.4f})")
        return 0
    run = await store.load(args.run or store.latest())
    if command == "looks":
        run = await spawner.looks(run, redo=args.redo, again=args.again)
        out(f"made {len(run.looks)} looks: pick one with `spawn pick N`")
    elif command == "pick":
        run = await spawner.pick(run, args.number)
        out(f"picked option {args.number}: next `spawn angles`")
    elif command == "angles":
        run = await spawner.angles(run, again=args.again)
        out(f"made {len(run.angles)} more angles")
    elif command == "voices":
        run = await spawner.voices(run, again=args.again)
        out(
            f"made {len(run.voice_options)} samples: pick one with `spawn pick-voice N`"
        )
    elif command == "pick-voice":
        run = await spawner.pick_voice(run, args.number)
        out(f"picked sample {args.number}: next `spawn approve-voice` (the owner's)")
    elif command == "voice":
        run = await spawner.attach_voice(run, args.clip, args.source)
        out("attached the voice clip; the provider's voice still needs approve-voice")
    elif command == "approve-voice":
        return approve(spawner, run, args.by, out, confirm, interactive)
    elif command == "intro":
        run = await spawner.intro(
            run, silent=args.silent, again=args.again, plan=load_plan(args.plan)
        )
        out("made the intro video")
    elif command == "report":
        page = write_report(run, store, spawner.storage)
        out(f"wrote {page}")
        return 0
    describe(run, out)
    return 0


def approve(
    spawner: Spawner,
    run: SpawnRun,
    by: str,
    out: Callable[[str], None],
    confirm: Callable[[str], str],
    interactive: Callable[[], bool],
) -> int:
    """ADR 0020 for a spawn run: typed by the owner at a terminal, never from a script,
    a pipe or a scheduled job. One approval pays for one voice for this exact clip."""
    if not interactive():
        raise StepError("run approve-voice yourself, in a terminal")
    if not by.strip():
        raise StepError("--by needs a name")
    handle = run.persona.core.handle
    sha = spawner.clip_sha256(run)
    price = voice_price(datetime.now(UTC))
    out(
        f"This allows ONE paid voice creation ({PROVIDER}, about USD {price}) for @{handle}."
    )
    if confirm(f"Type the handle ({handle}) to approve: ").strip() != handle:
        out("not approved")
        return EXIT_FAILED
    approve_voice(
        spawner.store.folder(run.run_id), run.persona.core.id, PROVIDER, sha, by.strip()
    )
    out("approved: the next `spawn intro` creates the voice")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return asyncio.run(run_command(Settings(), args, print))
    except Refused as refused:
        print(f"nothing was made: {refused}", file=sys.stderr)
        return EXIT_FAILED
    except (
        StepError,
        CannotApprove,
        NoSuchRun,
        NotAllowed,
        BackendNotReady,
        MissingCredentials,
        StyleNotReady,
        BudgetExceeded,
        StepFailed,
        TransientError,
        FileNotFoundError,
    ) as problem:
        print(f"failed: {problem}", file=sys.stderr)
        return EXIT_FAILED
    except (ValidationError, json.JSONDecodeError) as problem:
        print(f"the form isn't valid: {type(problem).__name__}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())

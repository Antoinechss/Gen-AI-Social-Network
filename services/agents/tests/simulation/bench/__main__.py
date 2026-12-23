"""python -m tests.simulation.bench COMMAND (docs/runbooks/engine-bench.md)

  characters [NAME ...] [--fake] [--max-usd USD]
      Write the genials' character files from the owner's forms (the real spawn text
      step, no media). Without --max-usd: a dry run that says what it would cost.
      --fake writes canned files instead, free, to try the bench.
  seasons [--genials a,b,c] [--fake-characters] [--max-usd USD]
      Only the first season of each genial (default: all), then a judge compares them:
      is the one from a form of a few words (noor) as rich as the others? No days.
  play GENIAL [--with a,b] [--crowd] [--fake-characters] [--max-usd USD]
      Play mode: comment and nudge as anyone, move on a day or a week, read what
      happened. Without --max-usd it plays on the canned model (free).
  judge FOLDER [--days N] [--max-usd USD]
      Judge a saved run again with today's judge, into a new folder (the first one is
      never changed). --days keeps its first N days, to compare with a shorter run.
      A post that already has a full verdict is not judged twice.
  page FOLDER
      Write a saved run's page again (after a change to the page or the scorecard).
  run [--round N | --genials a,b,c] [--days N] [--seed N] [--fake-characters]
      [--max-usd USD] [--progress]
      A seeded run of N days with the crowd. Without --max-usd: a dry run on the canned
      model, which prints the calls per model, the estimate and the cap to pass.

Nothing is ever paid without --max-usd, and a call that would pass it is never sent."""

import argparse
import asyncio
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from genai_social.agents.llm_models import SERVICE_ROOT
from genai_social.agents.schemas.persona import Persona
from genai_social.entitlements import PLANS, Kind
from genai_social.spawn.fakes import FakeSpawnLLM
from tests.simulation.bench import caching
from tests.simulation.bench import characters as chars
from tests.simulation.bench.crowd import plan_crowd
from tests.simulation.bench.llm import BenchRecordingLLM, estimated, spent, total
from tests.simulation.bench.output import write_outputs
from tests.simulation.bench.record import CostLine, RunRecord, load_record, record_of
from tests.simulation.bench.sim import ENGAGEMENT_HOURS, POST_HOURS, BenchSimulation
from tests.simulation.lab import load_persona
from tests.simulation.lab_form import load_form
from tests.simulation.lab_llm import LabGate, LabLedger, real_llm, suggested_cap
from tests.simulation.world import SimClock

RUNS = SERVICE_ROOT / ".lab" / "bench" / "runs"
ROUNDS: tuple[tuple[str, ...], ...] = (
    ("capucine", "malo", "yanis"),
    ("salome", "ozan", "elias"),
)
"""Three genials a round, in rotation: round 1 is the first, round 2 the second, round
3 the first again."""
SHORT_FORM = "noor"
"""The genial with a form of about ten words a field: in no round, named with --genials."""
DEFAULT_SEED = 1
DEFAULT_DAYS = 14


def say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def round_genials(number: int) -> tuple[str, ...]:
    return ROUNDS[(number - 1) % len(ROUNDS)]


# --- Characters ---


async def characters_dry_run(names: Sequence[str]) -> list[str]:
    llm = BenchRecordingLLM()
    for name in names:
        form = load_form(str(chars.FORMS / f"{name}.toml")).form
        await chars.write_character(name, form, llm)
    lines = estimated(llm.recorded, SimClock())
    usd = Decimal(str(total(lines)))
    return [
        f"Dry run: the character files of {', '.join(names)}. Nothing was paid.",
        *(
            f"  {line.model}: {line.calls} calls, about USD {line.usd:.3f}"
            for line in lines
        ),
        f"To write them: the same command with --max-usd {suggested_cap(usd):.2f}",
    ]


async def characters_real(names: Sequence[str], max_usd: Decimal) -> list[Path]:
    from genai_social.settings import get_settings

    key = get_settings().anthropic_api_key
    if key is None:
        raise RuntimeError("set ANTHROPIC_API_KEY (the environment or .env)")
    gate = LabGate(max_usd, out=say)
    ledger = LabLedger(gate)
    written = await chars.write_all(names, real_llm([], key, ledger), chars.CHARACTERS)
    say(f"spent USD {ledger.total:.3f} of the cap of USD {max_usd}")
    return written


# --- Runs ---


def stand_in(name: str) -> Persona:
    """A free character for a dry run when the real file isn't written yet: a form's
    canned file, or the lab's own genial under the name (Elias has no form)."""
    if (chars.FORMS / f"{name}.toml").exists():
        form = load_form(str(chars.FORMS / f"{name}.toml")).form
        return asyncio.run(chars.write_character(name, form, FakeSpawnLLM()))
    persona = load_persona("juno")
    core = persona.core.model_copy(
        update={
            "handle": name,
            "id": chars.bench_id(name),
            "display_name": name.title(),
        }
    )
    return persona.model_copy(update={"core": core})


def load_genials(
    names: Sequence[str], *, fake: bool, allow_stand_in: bool
) -> tuple[list[Persona], list[str]]:
    folder = chars.FAKE_CHARACTERS if fake else chars.CHARACTERS
    personas, stood_in = [], []
    for name in names:
        if (folder / f"{name}.json").exists():
            personas.append(chars.load_character(name, folder))
        elif allow_stand_in:
            personas.append(stand_in(name))
            stood_in.append(name)
        else:
            chars.load_character(name, folder)  # raises, saying what to do
    return personas, stood_in


def new_sim(
    personas: Sequence[Persona],
    days: int,
    seed: int,
    llm,
    crowd_llm,
    **kwargs,  # type: ignore[no-untyped-def]
) -> BenchSimulation:
    plan = plan_crowd(
        [
            (p.core.handle, p.core.location.city if p.core.location else "")
            for p in personas
        ],
        days,
        seed=seed,
        post_hours=POST_HOURS,
        last_hour=ENGAGEMENT_HOURS[-1],
    )
    return BenchSimulation(personas, llm=llm, crowd_llm=crowd_llm, plan=plan, **kwargs)


async def dry_run(
    personas: Sequence[Persona],
    days: int,
    seed: int,
    *,
    judge: bool = True,
    weekly: Mapping[Kind, int] | None = None,
) -> tuple[RunRecord, list[str]]:
    llm = BenchRecordingLLM()
    started = datetime.now(UTC)
    sim = new_sim(personas, days, seed, llm, llm, weekly=weekly)
    llm.clock = sim.clock
    await sim.run_days(days)
    record = record_of(
        sim, name="dry", seed=seed, days=days, real=False, started_at=started
    )
    if judge:
        from tests.simulation.bench.judge import judge_run

        record = await judge_run(record, llm)
    costs = estimated(llm.recorded, sim.clock)
    record = record.model_copy(update={"costs": tuple(costs)})
    usd = Decimal(str(total(costs)))
    lines = [
        (
            f"Dry run: {', '.join(p.core.handle for p in personas)}, {days} day(s), "
            f"seed {seed}. Nothing was paid."
        ),
        *_cost_lines(costs),
        (
            f"  total: {sum(c.calls for c in costs)} calls, about USD {usd:.2f} (an "
            "estimate; the lab's real runs cost about a third of their estimate)"
        ),
        f"To run it: the same command with --max-usd {suggested_cap(usd):.2f}",
        "Prompt caching of the system prompt (ADR 0059), engine calls only:",
        *caching.lines(llm.prompted),
    ]
    if sim.failures:
        lines += ["Failures:", *(f"  {f}" for f in sim.failures)]
    return record, lines


def _cost_lines(costs: Sequence[CostLine]) -> list[str]:
    return [
        f"  {c.category}, {c.model}: {c.calls} calls, about USD {c.usd:.3f}"
        for c in costs
    ]


async def real_run(
    personas: Sequence[Persona],
    days: int,
    seed: int,
    max_usd: Decimal,
    *,
    progress: bool,
    judge: bool = True,
    checkpoint: Callable[[RunRecord], object] = lambda _: None,
    weekly: Mapping[Kind, int] | None = None,
) -> RunRecord:
    """`checkpoint` saves the record as soon as the days are over and again once judged, so
    that nothing after it can lose what was paid for."""
    from genai_social.settings import get_settings

    key = get_settings().anthropic_api_key
    if key is None:
        raise RuntimeError("set ANTHROPIC_API_KEY (the environment or .env)")
    gate = LabGate(max_usd, out=say)
    ledger = LabLedger(gate)
    llm = real_llm(personas, key, ledger)
    started = datetime.now(UTC)
    sim = new_sim(
        personas,
        days,
        seed,
        llm,
        llm,
        progress=progress,
        over_cap=lambda: over(),
        weekly=weekly,
    )
    reserve = Decimal(0)
    if judge:
        from tests.simulation.bench.judge import judge_reserve

        reserve = judge_reserve(
            len(personas) * days * len(POST_HOURS), sim.clock, len(personas)
        )
    days_cap = max_usd - reserve
    if days_cap <= 0:
        raise SystemExit(
            f"the judge alone could cost USD {reserve:.2f}: raise --max-usd or pass --no-judge"
        )
    say(f"the days stop at USD {days_cap:.2f}, keeping USD {reserve:.2f} for the judge")

    def over() -> bool:
        return gate.refused or ledger.total >= days_cap

    stopped = None
    try:
        await sim.run_days(days)
    except Exception as error:  # noqa: BLE001 - what was made is still judged and saved
        stopped = f"the run broke ({type(error).__name__}: {str(error)[:200]})"
        say(stopped)
    if stopped is None and over():
        stopped = f"stopped at USD {ledger.total:.2f}, keeping USD {reserve:.2f} for the judge"
    record = record_of(
        sim,
        name="real",
        seed=seed,
        days=days,
        real=True,
        started_at=started,
        stopped=stopped,
    )
    checkpoint(record)
    if judge:
        from tests.simulation.bench.judge import judge_run

        record = await judge_run(record, llm, out=say)
        checkpoint(record)
    record = record.model_copy(update={"costs": tuple(spent(ledger))})
    say(f"spent USD {ledger.total:.3f} of the cap of USD {max_usd}")
    try:  # a report that fails must never lose what was paid for: the record comes first
        say(caching.billed(ledger))
    except Exception as error:  # noqa: BLE001
        say(f"prompt cache: not measured ({type(error).__name__}: {error})")
    return record


async def judge_again(
    folder: Path, days: int | None, max_usd: Decimal | None, out: Path
) -> list[str]:
    """Judge a saved run with today's judge. The old folder is read, never written."""
    from tests.simulation.bench.judge import first_days, judge_run

    record = load_record(folder)
    if days is not None:
        record = first_days(record, days)
    # A verdict from an older judge lacks the new measures: that post is judged again.
    record = record.model_copy(
        update={
            "verdicts": tuple(v for v in record.verdicts if v.wait_next is not None),
            "seasons": (),
        }
    )
    if max_usd is None:
        canned = BenchRecordingLLM()
        await judge_run(record, canned)
        costs = estimated(canned.recorded, SimClock())
        return ["Dry run. Nothing was paid.", *_cost_lines(costs)]
    from genai_social.settings import get_settings

    key = get_settings().anthropic_api_key
    if key is None:
        raise RuntimeError("set ANTHROPIC_API_KEY (the environment or .env)")
    ledger = LabLedger(LabGate(max_usd, out=say))
    record = await judge_run(record, real_llm([], key, ledger), out=say)
    made = out / f"{record.started_at:%Y%m%d-%H%M%S}-rejudged-{record.key()}"
    record.save(made)
    say(f"spent USD {ledger.total:.3f} of the cap of USD {max_usd}")
    return [*write_outputs(record, made, out), str(made / "page.html")]


async def seasons_only(
    personas: Sequence[Persona], seed: int, max_usd: Decimal | None
) -> list[str]:
    from tests.simulation.bench import seasons

    started = datetime.now(UTC)
    folder = seasons.SEASONS / f"{started:%Y%m%d-%H%M%S}"
    llm: Any
    ledger = None
    if max_usd is None:
        llm = BenchRecordingLLM()
    else:
        from genai_social.settings import get_settings

        key = get_settings().anthropic_api_key
        if key is None:
            raise RuntimeError("set ANTHROPIC_API_KEY (the environment or .env)")
        ledger = LabLedger(LabGate(max_usd, out=say))
        llm = real_llm(personas, key, ledger)
    sim = new_sim(personas, 1, seed, llm, llm)
    by_id = {p.core.id: p.core.handle for p in personas}

    def refused() -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for d in sim.story.trace:
            if kind := {
                "season": "sent back",
                "season_ideas": "ideas, the best first",
                "season_pick": "the three it wrote, the one kept first",
            }.get(d.step):
                found.setdefault(by_id[d.persona_id], []).append(
                    f"{kind}: {d.reasoning or ''}"
                )
        return found

    def write(made, rich):  # type: ignore[no-untyped-def]
        text = "\n".join(seasons.lines(personas, made, rich, refused()))
        return seasons.save(folder, "seasons.md", text), text

    made = await seasons.write_seasons(sim, personas, lambda m: write(m, {}))
    rich = await seasons.compare(llm, personas, made)
    path, text = write(made, rich)
    if ledger is None:
        costs = estimated(llm.recorded, sim.clock)
        usd = Decimal(str(total(costs)))
        return [
            "Dry run. Nothing was paid.",
            *_cost_lines(costs),
            f"To run it: the same command with --max-usd {suggested_cap(usd):.2f}",
            str(path),
        ]
    return [
        text,
        str(path),
        f"spent USD {ledger.total:.3f} of the cap of USD {max_usd}",
    ]


PLAY_DAYS = 60
"""How far ahead the crowd is planned in play mode."""


async def play_loop(
    names: Sequence[str],
    personas: Sequence[Persona],
    *,
    seed: int,
    crowd: bool,
    max_usd: Decimal | None,
) -> None:
    from tests.simulation.bench.crowd import CrowdPlan
    from tests.simulation.bench.play import HELP, Play

    llm: Any
    if max_usd is None:
        llm = BenchRecordingLLM()
        gate = None
        spent_now = lambda: "nothing (canned model)"
    else:
        from genai_social.settings import get_settings

        key = get_settings().anthropic_api_key
        if key is None:
            raise RuntimeError("set ANTHROPIC_API_KEY (the environment or .env)")
        gate = LabGate(max_usd, out=say)
        ledger = LabLedger(gate)
        llm = real_llm(personas, key, ledger)
        spent_now = lambda: f"USD {ledger.total:.3f} of USD {max_usd}"
    plan = (
        plan_crowd(
            [
                (p.core.handle, p.core.location.city if p.core.location else "")
                for p in personas
            ],
            PLAY_DAYS,
            seed=seed,
            post_hours=POST_HOURS,
            last_hour=ENGAGEMENT_HOURS[-1],
        )
        if crowd
        else CrowdPlan(seed)
    )
    plan.nudges = []  # in play mode, the owner nudges
    sim = BenchSimulation(
        personas,
        llm=llm,
        crowd_llm=llm,
        plan=plan,
        over_cap=(lambda: gate.refused) if gate else None,
    )
    play = Play(sim, names[0], seed=seed, real=max_usd is not None, spent=spent_now)
    async with sim.opened():
        print(HELP)
        while True:
            try:
                line = await asyncio.to_thread(
                    input, f"@{play.focus} day {sim.day_count}> "
                )
            except EOFError:
                break
            try:
                out = await play.step(line)
            except SystemExit:
                break
            except ValueError as exc:
                out = [f"? {exc}"]
            print("\n".join(out), flush=True)
        if sim.day_count:
            print(play.write_page())


def save(record: RunRecord, out: Path) -> Path:
    """Save the run, write its page, and print its scorecard."""
    stamp = f"{record.started_at:%Y%m%d-%H%M%S}"
    kind = "real" if record.real else "dry"
    folder = out / f"{stamp}-{kind}-{record.key()}"
    record.save(folder)
    print("\n".join(write_outputs(record, folder, out)))
    return folder


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tests.simulation.bench",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    characters = commands.add_parser("characters", help="write the character files")
    characters.add_argument("names", nargs="*", help="default: every form")
    characters.add_argument("--fake", action="store_true", help="canned files, free")
    characters.add_argument("--max-usd", type=Decimal)
    run = commands.add_parser("run", help="a seeded run with the crowd")
    who = run.add_mutually_exclusive_group()
    who.add_argument("--round", type=int, help="round N: three genials in rotation")
    who.add_argument("--genials", help="handles, comma separated")
    run.add_argument("--days", type=int, default=DEFAULT_DAYS)
    run.add_argument("--seed", type=int, default=DEFAULT_SEED)
    run.add_argument("--fake-characters", action="store_true")
    run.add_argument("--no-judge", action="store_true")
    run.add_argument("--max-usd", type=Decimal)
    run.add_argument("--out", type=Path, default=RUNS)
    run.add_argument("--progress", action="store_true")
    run.add_argument(
        "--plan",
        choices=sorted(PLANS),
        help="posts a week as this plan gives them (default: a photo and a video a day)",
    )
    only = commands.add_parser("seasons", help="only the seasons, compared")
    only.add_argument("--genials", help="names, comma separated (default: all)")
    only.add_argument("--seed", type=int, default=DEFAULT_SEED)
    only.add_argument("--fake-characters", action="store_true")
    only.add_argument("--max-usd", type=Decimal)
    play = commands.add_parser("play", help="play mode, in the terminal")
    play.add_argument("genial", help="the genial you look at first")
    play.add_argument("--with", dest="others", help="more genials, comma separated")
    play.add_argument("--crowd", action="store_true", help="the crowd writes too")
    play.add_argument("--seed", type=int, default=DEFAULT_SEED)
    play.add_argument("--fake-characters", action="store_true")
    play.add_argument("--max-usd", type=Decimal)
    judge = commands.add_parser("judge", help="judge a saved run again")
    judge.add_argument("folder", type=Path)
    judge.add_argument("--days", type=int)
    judge.add_argument("--max-usd", type=Decimal)
    judge.add_argument("--out", type=Path, default=RUNS)
    page = commands.add_parser("page", help="write a saved run's page again")
    page.add_argument("folder", type=Path)
    args = parser.parse_args(argv)

    if args.command == "play":
        names = [args.genial, *(args.others.split(",") if args.others else [])]
        personas, stood_in = load_genials(
            names, fake=args.fake_characters, allow_stand_in=args.max_usd is None
        )
        if stood_in:
            say(
                f"not written yet, a canned stand-in is used for: {', '.join(stood_in)}"
            )
        asyncio.run(
            play_loop(
                names,
                personas,
                seed=args.seed,
                crowd=args.crowd,
                max_usd=args.max_usd,
            )
        )
        return 0

    if args.command == "seasons":
        everyone = [*(n for r in ROUNDS for n in r), SHORT_FORM]
        names = args.genials.split(",") if args.genials else everyone
        personas, stood_in = load_genials(
            names, fake=args.fake_characters, allow_stand_in=args.max_usd is None
        )
        if stood_in:
            say(f"a canned stand-in is used for: {', '.join(stood_in)}")
        print("\n".join(asyncio.run(seasons_only(personas, args.seed, args.max_usd))))
        return 0

    if args.command == "judge":
        print(
            "\n".join(
                asyncio.run(judge_again(args.folder, args.days, args.max_usd, args.out))
            )
        )
        return 0

    if args.command == "page":
        record = load_record(args.folder)
        print("\n".join(write_outputs(record, args.folder, args.folder.parent)))
        print(args.folder / "page.html")
        return 0

    if args.command == "characters":
        names = args.names or chars.form_names()
        if args.fake:
            paths = asyncio.run(
                chars.write_all(names, FakeSpawnLLM(), chars.FAKE_CHARACTERS)
            )
            print("\n".join(map(str, paths)) or "already written")
            return 0
        todo = chars.missing(names, chars.CHARACTERS)
        if not todo:
            print(f"every file is already in {chars.CHARACTERS}")
            return 0
        if args.max_usd is None:
            print("\n".join(asyncio.run(characters_dry_run(todo))))
            return 0
        paths = asyncio.run(characters_real(todo, args.max_usd))
        print("\n".join(map(str, paths)))
        return 0

    names = (
        args.genials.split(",")
        if args.genials
        else list(round_genials(args.round or 1))
    )
    real = args.max_usd is not None
    weekly = dict(PLANS[args.plan]) if args.plan else None
    personas, stood_in = load_genials(
        names, fake=args.fake_characters, allow_stand_in=not real
    )
    if stood_in:
        say(f"not written yet, a canned stand-in is used for: {', '.join(stood_in)}")
    if not real:
        record, lines = asyncio.run(
            dry_run(
                personas, args.days, args.seed, judge=not args.no_judge, weekly=weekly
            )
        )
        print("\n".join(lines))
        print(f"canned run (for the bench itself): {save(record, args.out)}")
        return 0
    record = asyncio.run(
        real_run(
            personas,
            args.days,
            args.seed,
            args.max_usd,
            progress=args.progress,
            judge=not args.no_judge,
            checkpoint=lambda r: r.save(
                args.out / f"{r.started_at:%Y%m%d-%H%M%S}-unsaved"
            ),
            weekly=weekly,
        )
    )
    print(save(record, args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())

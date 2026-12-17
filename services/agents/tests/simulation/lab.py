"""python -m tests.simulation.lab [--scenario rules] [--persona FILE ...] [--days N]
                                 [--form FILE ...] [--max-usd USD] [--out DIR]

The engine lab: the real posting, reply and reflection workflows on a scripted scenario,
with the real text models. No image, video, voice or music is ever made, and no database
is needed.

Without --max-usd it is a dry run: nothing is paid, it prints what a real run would call
and cost. With --max-usd it calls the models, refuses any call that would pass the cap,
and writes one page per genial (docs/runbooks/engine-lab.md)."""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from genai_social.agents.llm_models import SERVICE_ROOT
from genai_social.agents.schemas.persona import Persona
from tests.simulation import lab_scenario
from tests.simulation.lab_form import LabForm, load_form, written
from tests.simulation.lab_llm import (
    Call,
    LabGate,
    LabLedger,
    RecordingLLM,
    estimate,
    real_llm,
    suggested_cap,
)
from tests.simulation.lab_page import render
from tests.simulation.lab_run import LabSimulation
from tests.simulation.lab_scenario import LabScenario

PERSONAS = Path(__file__).parent / "lab_personas"
DEFAULT_OUT = SERVICE_ROOT / ".lab"


def load_persona(name_or_path: str) -> Persona:
    """A persona file, or the name of one in lab_personas/."""
    path = Path(name_or_path)
    if not path.is_file():
        path = PERSONAS / f"{name_or_path}.json"
    data = json.loads(path.read_text())
    persona = Persona.model_validate(data.get("data", data))
    if persona.core.content_mode == "knowledge":
        raise ValueError(
            "the lab has no real web pages, and a real model is never paired with "
            "fake ones: use a genial that isn't a knowledge one"
        )
    return persona


@dataclass
class DryRun:
    calls: list[Call]
    usd: Decimal
    lines: list[str]


async def dry_run(
    personas: list[Persona], lab: LabScenario, forms: Sequence[LabForm] = ()
) -> DryRun:
    """The whole scenario on the canned model, to count what a real one would be asked."""
    calls: list[Call] = []
    personas = list(personas)
    for lab_form in forms:
        writer = RecordingLLM()
        personas.append(await written(lab_form, writer))
        calls += writer.recorded
    for persona in personas:
        llm = RecordingLLM()
        sim = LabSimulation(persona, lab, llm=llm)
        await sim.run()
        if sim.failures:
            raise RuntimeError("; ".join(sim.failures))
        calls += llm.recorded
    models = estimate(calls, sim.clock)
    total = sum((m.usd for m in models), Decimal(0))
    lines = [
        (
            f"Dry run of '{lab.name}': {len(personas)} genial(s), {lab.days} day(s). "
            "Nothing was paid."
        ),
        *(f"  {m.model}: {m.calls} calls, about USD {m.usd:.3f}" for m in models),
        (
            f"  total: {len(calls)} calls, about USD {total:.2f} (an estimate: rewrites "
            "and longer memory can add to it)"
        ),
        f"To run it: the same command with --max-usd {suggested_cap(total):.2f}",
    ]
    return DryRun(calls, total, lines)


async def real_run(
    personas: list[Persona],
    lab: LabScenario,
    max_usd: Decimal,
    out: Path,
    progress: bool,
    forms: Sequence[LabForm] = (),
) -> list[Path]:
    from genai_social.settings import get_settings

    key = get_settings().anthropic_api_key
    if key is None:
        raise RuntimeError("set ANTHROPIC_API_KEY (the environment or .env)")

    def say(line: str) -> None:
        print(line, file=sys.stderr, flush=True)

    gate = LabGate(max_usd, out=say)
    ledger = LabLedger(gate)
    personas, watched = list(personas), {}
    for lab_form in forms:  # one paid call each, under the same cap
        persona = await written(lab_form, real_llm([], key, ledger))
        personas.append(persona)
        watched[persona.core.id] = lab_form.watch
    llm = real_llm(personas, key, ledger)
    pages = []
    out.mkdir(parents=True, exist_ok=True)
    stamp = f"{datetime.now(UTC):%Y%m%d-%H%M}"
    for persona in personas:
        before, count = ledger.total, len(ledger.reservations)
        sim = LabSimulation(
            persona, lab, llm=llm, progress=progress, over_cap=lambda: gate.refused
        )
        await sim.run()
        daily_life = sum(
            (
                ledger.cost(i)
                for i, r in ledger.reservations.items()
                if r.persona_id == persona.core.id
                and not (r.workflow_id or "").startswith("sim-post-")
            ),
            Decimal(0),
        )
        days = max(1, len(sim.days))
        header = [
            (
                f"Scenario '{lab.name}', {len(sim.days)} of {lab.days} day(s), real text "
                "models, no media."
            ),
            (
                f"Cost: {len(ledger.reservations) - count} calls, USD "
                f"{ledger.total - before:.3f}. Replies and reflection: USD {daily_life:.3f}, "
                f"about USD {daily_life / days * 30:.2f} a month."
            ),
        ]
        if gate.refused:
            header.append(f"Stopped early: the cap of USD {max_usd} was reached.")
        page = out / f"{stamp}-{lab.name}-{persona.core.handle}.md"
        watch = watched.get(persona.core.id)
        page.write_text(render(sim, header, form_watch=watch))
        pages.append(page)
    say(f"spent USD {ledger.total:.3f} of the cap of USD {max_usd}")
    return pages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tests.simulation.lab",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--scenario", default="rules", help="a name or a .toml file")
    parser.add_argument(
        "--persona",
        action="append",
        help="a persona .json file or a name in lab_personas/ (repeat for several)",
    )
    parser.add_argument(
        "--form",
        action="append",
        help="a spawn form .toml or a name in lab_forms/: the file is written from it",
    )
    parser.add_argument("--days", type=int, help="only the first N days")
    parser.add_argument(
        "--max-usd", type=Decimal, help="call the real models, up to this much"
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--progress", action="store_true", help="say what it's doing")
    args = parser.parse_args(argv)
    lab = lab_scenario.load(args.scenario)
    if args.days:
        lab = lab.first_days(args.days)
    forms = [load_form(name) for name in args.form or []]
    named = args.persona or ([] if forms else ["juno"])
    personas = [load_persona(name) for name in named]
    if args.max_usd is None:
        print("\n".join(asyncio.run(dry_run(personas, lab, forms)).lines))
        return 0
    pages = asyncio.run(
        real_run(personas, lab, args.max_usd, args.out, args.progress, forms)
    )
    print("\n".join(str(page) for page in pages))
    return 0


if __name__ == "__main__":
    sys.exit(main())

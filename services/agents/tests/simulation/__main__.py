"""python -m tests.simulation [--days 14] [--persona HANDLE ...] [--seed] [--json FILE]

Runs the imported personas (services/agents/personas/) unless told otherwise."""

import argparse
import asyncio
import json
from pathlib import Path

from tests.simulation.personas import available, default_personas, seeded
from tests.simulation.runner import simulate
from tests.simulation.scenario import Scenario, default_comments


def main() -> None:
    parser = argparse.ArgumentParser(prog="tests.simulation", description=__doc__)
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument(
        "--persona",
        action="append",
        help="a handle, from the imported or the seed personas (repeat for several)",
    )
    parser.add_argument(
        "--seed", action="store_true", help="run the 3 seed personas instead"
    )
    parser.add_argument("--progress", action="store_true", help="say what it's doing")
    parser.add_argument("--json", type=Path, help="also write the report here")
    args = parser.parse_args()
    everyone = available()
    unknown = sorted(set(args.persona or []) - everyone.keys())
    if unknown:
        parser.error(f"unknown personas {unknown}; known: {sorted(everyone)}")
    if args.persona:
        personas = [everyone[handle] for handle in args.persona]
    else:
        personas = seeded() if args.seed else default_personas()
    handles = [p.core.handle for p in personas]
    scenario = Scenario(days=args.days, comments=default_comments(handles, args.days))
    report = asyncio.run(simulate(personas, scenario, args.progress))
    print(report.render())
    if args.json:
        args.json.write_text(json.dumps(report.to_dict(), indent=2, default=str))


if __name__ == "__main__":
    main()

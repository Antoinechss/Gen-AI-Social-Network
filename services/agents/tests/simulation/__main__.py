"""python -m tests.simulation [--days 14] [--persona HANDLE ...] [--json FILE]"""

import argparse
import asyncio
import json
from pathlib import Path

from genai_social.agents.schemas.persona import Persona
from genai_social.dev.seed import PERSONAS
from genai_social.personas.manifest import REPO_FOLDER
from tests.simulation.runner import simulate
from tests.simulation.scenario import Scenario, default_comments


def available() -> dict[str, Persona]:
    """The seed personas, and the repo's imported ones."""
    found = {p.core.handle: p for p in PERSONAS}
    for path in sorted(REPO_FOLDER.glob("*.json")):
        if path.name != "manifest.json":
            persona = Persona.model_validate_json(path.read_bytes())
            found[persona.core.handle] = persona
    return found


def main() -> None:
    parser = argparse.ArgumentParser(prog="tests.simulation", description=__doc__)
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument(
        "--persona",
        action="append",
        help="a handle (repeat for several); default: the seed personas",
    )
    parser.add_argument("--progress", action="store_true", help="say what it's doing")
    parser.add_argument("--json", type=Path, help="also write the report here")
    args = parser.parse_args()
    everyone = available()
    handles = args.persona or [p.core.handle for p in PERSONAS]
    unknown = sorted(set(handles) - everyone.keys())
    if unknown:
        parser.error(f"unknown personas {unknown}; known: {sorted(everyone)}")
    scenario = Scenario(days=args.days, comments=default_comments(handles, args.days))
    report = asyncio.run(
        simulate([everyone[h] for h in handles], scenario, args.progress)
    )
    print(report.render())
    if args.json:
        args.json.write_text(json.dumps(report.to_dict(), indent=2, default=str))


if __name__ == "__main__":
    main()

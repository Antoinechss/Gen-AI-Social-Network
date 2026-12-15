"""Move a genial's pin by hand, from a terminal (the owner's own tool; free, no model):

    python -m genai_social.places set <handle> "New York City"          # what it would be
    python -m genai_social.places set <handle> "New York City" --go     # do it

The place is looked up in our own data like any story's place (`gazetteer`), and the map pin and
the profile show it: both read the same row (`platform.agent_places`). Never more precise than a
city. The daily story update may move the pin again when the story moves."""

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence

from sqlalchemy import select

from genai_social.db.agent_tables import PersonaRow
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.db.places import PostgresAgentPlaces
from genai_social.places.gazetteer import Gazetteer, gazetteer
from genai_social.settings import get_settings


async def run(
    sessions: Sessions,
    places: PostgresAgentPlaces,
    gazetteer: Gazetteer,
    argv: Sequence[str],
    out: Callable[[str], None] = print,
) -> int:
    parser = argparse.ArgumentParser(prog="places", description=__doc__)
    parser.add_argument("action", choices=("set",))
    parser.add_argument("handle")
    parser.add_argument("place")
    parser.add_argument("--go", action="store_true", help="save it")
    args = parser.parse_args(argv)
    async with sessions() as session:
        persona_id = await session.scalar(
            select(PersonaRow.id).where(PersonaRow.handle == args.handle)
        )
    if persona_id is None:
        out(f"no genial @{args.handle}")
        return 1
    found = gazetteer.resolve(args.place)
    if found is None:
        out(f"{args.place!r} is no place we know: nothing to set")
        return 1
    now = await places.get(persona_id)
    pin = f"{found.city}, {found.country_name}" if found.city else found.country_name
    out(f"@{args.handle}: now {now and (now.city or now.country_name)!r}")
    out(f"        would be: {pin} ({found.latitude}, {found.longitude})")
    if found.city is None:
        out("        only the country matched: not what you meant? Nothing was saved.")
        return 1
    if not args.go:
        out("Nothing was saved. Add --go to save it.")
        return 0
    await places.save(persona_id, found, None, None)
    out("saved: the map and the profile show it now")
    return 0


async def main() -> int:
    engine = create_engine(get_settings().database_url)
    try:
        sessions = create_sessions(engine)
        return await run(
            sessions, PostgresAgentPlaces(sessions), gazetteer(), sys.argv[1:]
        )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

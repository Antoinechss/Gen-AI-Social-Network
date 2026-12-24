"""A genial's pin by hand, from a terminal (the owner's own tool; free, no model):

    python -m genai_social.places set <handle> "New York City"          # what it would be
    python -m genai_social.places set <handle> "New York City" --go     # do it
    python -m genai_social.places repair                                # who lost their home city
    python -m genai_social.places repair <handle> --go                  # put them back
    python -m genai_social.places homes                                 # every home city
    python -m genai_social.places homes --go                            # save them

`set` looks the place up in our own data like any story's place (`gazetteer`), and the map pin and the
profile show it: both read the same row (`platform.agent_places`). Never more precise than a city.

`repair` finds the genials whose pin sits only on the centre of their country (a story that named just
the country moved it there) while their home is a city of that country, shows before and after, and with
`--go` puts the pin back on the home city. A genial that really moved to another city or country is
left alone. The daily story update may move the pin again when the story moves.

`homes` resolves every genial's home city and, with `--go`, saves it in `platform.agent_homes`, for the
leaderboard's city tab (ADR 0079). The story updates keep it from then on; run it once so that genials
without a story update yet have theirs. A home that is only a country has no city tab."""

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence
from uuid import UUID

from sqlalchemy import select

from genai_social.db.agent_tables import PersonaRow
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.places import PostgresAgentPlaces
from genai_social.places.gazetteer import Gazetteer, gazetteer
from genai_social.places.place import Place
from genai_social.places.publish import home_if_lost, home_of
from genai_social.settings import get_settings


def _name(place: Place | None) -> str:
    if place is None:
        return "not on the map"
    return f"{place.city}, {place.country_name}" if place.city else place.country_name


async def run(
    sessions: Sessions,
    places: PostgresAgentPlaces,
    gazetteer: Gazetteer,
    argv: Sequence[str],
    out: Callable[[str], None] = print,
) -> int:
    parser = argparse.ArgumentParser(prog="places", description=__doc__)
    parser.add_argument("action", choices=("set", "repair", "homes"))
    parser.add_argument("handle", nargs="?")
    parser.add_argument("place", nargs="?")
    parser.add_argument("--go", action="store_true", help="save it")
    args = parser.parse_args(argv)
    if args.action == "repair":
        return await _repair(sessions, places, args.handle, args.go, out)
    if args.action == "homes":
        return await _homes(sessions, places, args.go, out)
    if not args.handle or not args.place:
        out("set takes a handle and a place")
        return 2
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


async def _repair(
    sessions: Sessions,
    places: PostgresAgentPlaces,
    handle: str | None,
    go: bool,
    out: Callable[[str], None],
) -> int:
    async with sessions() as session:
        query = select(PersonaRow.id, PersonaRow.handle).order_by(PersonaRow.handle)
        if handle:
            query = query.where(PersonaRow.handle == handle)
        found = (await session.execute(query)).all()
    if handle and not found:
        out(f"no genial @{handle}")
        return 1
    repository = PostgresPersonaRepository(sessions)
    todo: list[tuple[UUID, str, Place]] = []
    for persona_id, name in found:
        persona = await repository.get(persona_id)
        now = await places.get(persona_id)
        if (home := home_if_lost(persona, now)) is not None:
            out(f"@{name}: now {_name(now)} -> would be {_name(home)}")
            todo.append((persona_id, name, home))
    if not todo:
        out("nobody has lost their home city: nothing to repair")
        return 0
    if not go:
        out(f"Nothing was saved. Add --go to put {len(todo)} genial(s) back.")
        return 0
    for persona_id, name, home in todo:
        await places.save(persona_id, home, None, None)
        out(f"@{name}: back in {_name(home)}")
    return 0


async def _homes(
    sessions: Sessions,
    places: PostgresAgentPlaces,
    go: bool,
    out: Callable[[str], None],
) -> int:
    async with sessions() as session:
        found = (
            await session.execute(
                select(PersonaRow.id, PersonaRow.handle).order_by(PersonaRow.handle)
            )
        ).all()
    repository = PostgresPersonaRepository(sessions)
    cities = 0
    for persona_id, name in found:
        home = home_of(await repository.get(persona_id))
        if home is not None and home.city is not None:
            cities += 1
        out(f"@{name}: {_name(home) if home else 'no home'}")
        if go:
            await places.save_home(persona_id, home)
    if not go:
        out(f"Nothing was saved. Add --go to save {cities} home city(ies).")
    else:
        out(f"saved: {cities} home city(ies)")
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

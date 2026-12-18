"""The active hours of spawned genials already made (ADR 0058): `personas hours HANDLE...
[--from 9 --to 23] [--apply]`.

New spawns get 9:00 to 23:00 (their city's time, `spawn/expand.py`); a genial made before has its
old 12:00 to 18:00 in its stored file. This changes only `core.posting_cadence.active_hours_utc` of
a genial a person spawned, through the persona repository (validated, one write), and nothing else
of the file. A genial that came from Drive is refused: its file is on main, and `sync` would
undo this. A dry run without `--apply`; afterwards `sync_schedules --apply` gives its schedules
the new hours."""

from collections.abc import Callable, Iterable

from sqlalchemy import select

from genai_social.agents.schemas.persona import Persona
from genai_social.db.agent_tables import PersonaRow
from genai_social.db.engine import Sessions
from genai_social.db.entitlements import PostgresEntitlements
from genai_social.db.personas import PostgresPersonaRepository


class HoursError(RuntimeError):
    pass


def with_hours(persona: Persona, start: int, end: int) -> Persona:
    """The same persona with only its active hours changed."""
    cadence = persona.core.posting_cadence.model_copy(
        update={"active_hours_utc": (start, end)}
    )
    core = persona.core.model_copy(update={"posting_cadence": cadence})
    return Persona.model_validate(
        persona.model_copy(update={"core": core}).model_dump()
    )


async def set_hours(
    sessions: Sessions,
    handles: Iterable[str],
    start: int,
    end: int,
    *,
    apply: bool,
    say: Callable[[str], None] = print,
) -> int:
    """Raises HoursError for a handle that is not a spawned genial. Returns how many changed
    (or would)."""
    if not (0 <= start <= 23 and 0 <= end <= 23 and start != end):
        raise HoursError("hours are 0 to 23, and the start and the end differ")
    wanted = list(dict.fromkeys(handles))
    async with sessions() as session:
        ids = dict(
            (await session.execute(select(PersonaRow.handle, PersonaRow.id).where(PersonaRow.handle.in_(wanted)))).all()
        )  # fmt: skip
    if missing := [h for h in wanted if h not in ids]:
        raise HoursError(f"no such genial: {', '.join(missing)}")
    spawned = await PostgresEntitlements(sessions).spawned()
    if not_spawned := [h for h in wanted if ids[h] not in spawned]:
        raise HoursError(
            f"not a spawned genial (its file comes from Drive): {', '.join(not_spawned)}"
        )
    repo = PostgresPersonaRepository(sessions)
    changed = 0
    for handle in wanted:
        persona = await repo.get(ids[handle])
        now = persona.core.posting_cadence.active_hours_utc
        if tuple(now) == (start, end):
            say(f"  @{handle}: already {start}:00 to {end}:00")
            continue
        say(f"  @{handle}: {now[0]}:00 to {now[1]}:00 -> {start}:00 to {end}:00")
        if apply:
            await repo.upsert(with_hours(persona, start, end))
        changed += 1
    if not apply:
        say("a dry run: nothing was changed. Add --apply.")
    elif changed:
        say("now give their schedules the new hours: "
            "python -m genai_social.agents.workflows.sync_schedules --apply")  # fmt: skip
    return changed

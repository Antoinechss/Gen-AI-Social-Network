"""Make the small pictures of spawned genials again, from the whole picture we already
have (media/frames.py `square_jpeg`, from the top). Free, safe to repeat, and a dry run
unless asked to apply."""

import asyncio
import hashlib
from collections.abc import Callable
from uuid import UUID, uuid5

from sqlalchemy import select, update

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import PublicMedia
from genai_social.db.agent_tables import PersonaRow
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import AgentAvatarRow
from genai_social.media.frames import square_jpeg
from genai_social.media.storage import SCHEME, MediaStorage, NotOurMedia
from genai_social.personas.avatars import SIDE

Say = Callable[[str], None]


async def redraw_avatars(
    sessions: Sessions,
    storage: MediaStorage,
    public: PublicMedia,
    *,
    apply: bool,
    say: Say,
) -> int:
    """Every spawned genial that isn't archived. Returns how many couldn't be done."""
    query = (
        select(
            PersonaRow.id,
            PersonaRow.handle,
            PersonaRow.published_at,
            AgentAvatarRow.name,
            AgentAvatarRow.picture_name,
        )
        .join(AgentAvatarRow, AgentAvatarRow.persona_id == PersonaRow.id)
        .where(PersonaRow.owner_user_id.is_not(None), PersonaRow.archived_at.is_(None))
        .order_by(PersonaRow.handle)
    )
    async with sessions() as session:
        genials = (await session.execute(query)).all()
    failed = changed = 0
    for genial in genials:
        if genial.picture_name is None:
            say(f"@{genial.handle}: no whole picture to cut from, left as it is")
            failed += 1
            continue
        try:
            name = await asyncio.to_thread(
                _cut, storage, genial.id, genial.picture_name
            )
        except (NotOurMedia, OSError, StepFailed) as exc:
            say(f"@{genial.handle}: not redrawn ({type(exc).__name__})")
            failed += 1
            continue
        if name == genial.name:
            say(f"@{genial.handle}: already right")
            continue
        changed += 1
        if not apply:
            say(f"@{genial.handle}: would be redrawn")
            continue
        async with sessions.begin() as session:
            await session.execute(
                update(AgentAvatarRow)
                .where(AgentAvatarRow.persona_id == genial.id)
                .values(name=name)
            )
        if genial.published_at is not None:
            # A failure is repaired by the media sync.
            await public.publish(f"{SCHEME}{name}")
            await public.withdraw(f"{SCHEME}{genial.name}")
        say(f"@{genial.handle}: redrawn")
    say(f"{len(genials)} spawned genial(s), {changed} to change, {failed} skipped")
    if changed and not apply:
        say("dry run: nothing was changed. Add --apply to redraw them.")
    return failed


def _cut(storage: MediaStorage, persona_id: UUID, picture: str) -> str:
    """Save the new small picture and return its name, which is its content's."""
    data = square_jpeg(storage.path(f"{SCHEME}{picture}"), SIDE, from_top=True)
    name = f"{uuid5(persona_id, hashlib.sha256(data).hexdigest())}.jpg"
    with storage.incoming() as incoming:
        incoming.write_bytes(data)
        storage.save(incoming, name)
    return name

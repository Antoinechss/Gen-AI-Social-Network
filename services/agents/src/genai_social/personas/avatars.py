"""Agents' avatars (issue #161, ADR 0027).

An avatar is the persona's `avatar.png`, or else the center of its front reference image
(a faceless persona: of its first style image). Only a square, downscaled copy that we
encode again is ever made public: never a persona's file itself. `personas sync` puts the
copy in our media storage and names it in platform.agent_avatars; publishing.py makes it
public, as it does posts' files, and removes the one it replaces.
"""

import asyncio
from pathlib import Path
from uuid import UUID, uuid5

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from genai_social.agents.reasoning.ports import PublicMedia
from genai_social.agents.schemas.archetypes import EmbodiedModule, FacelessModule
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.schemas.shared import ASSETS_ROOT
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import AgentAvatarRow
from genai_social.media.frames import square_jpeg
from genai_social.media.storage import SCHEME, MediaStorage
from genai_social.personas.checks import AVATAR_FILE
from genai_social.personas.manifest import Entry, sha256

SIDE = 512
FRONT_IMAGE = "reference_front.png"


def source_name(persona: Persona, entry: Entry) -> str | None:
    """The file the avatar is made from, among those imported for this persona. A file
    left over from an earlier import isn't one."""
    if AVATAR_FILE in entry.files:
        return AVATAR_FILE
    module = persona.module
    if isinstance(module, EmbodiedModule):
        names = [Path(path).name for path in module.reference_images]
        names.sort(key=lambda name: name != FRONT_IMAGE)  # stable: the front one first
    elif isinstance(module, FacelessModule):
        names = [Path(path).name for path in module.style_reference_images]
    else:
        names = []
    return next((name for name in names if name in entry.files), None)


class Avatars:
    def __init__(
        self,
        sessions: Sessions,
        storage: MediaStorage,
        public: PublicMedia,
        assets_dir: Path,
    ) -> None:
        self._sessions = sessions
        self._storage = storage
        self._public = public
        self._assets = assets_dir

    async def update(self, persona: Persona, entry: Entry) -> str | None:
        """Make the persona's avatar from its files and publish it; with no image, it
        has none. Safe to repeat. Returns the avatar's name."""
        source = source_name(persona, entry)
        name = None
        if source is not None:
            path = self._assets / ASSETS_ROOT / persona.core.handle / source
            name = await asyncio.to_thread(self._store, persona.core.id, path)
        old = await self._name(persona.core.id, name)
        if name is not None:
            # A failure is repaired by the media sync.
            await self._public.publish(f"{SCHEME}{name}")
        if old is not None and old != name:
            await self._public.withdraw(f"{SCHEME}{old}")
        return name

    def _store(self, persona_id: UUID, source: Path) -> str:
        data = square_jpeg(source, SIDE)
        # Named by its content: a new avatar gets a new URL.
        name = f"{uuid5(persona_id, sha256(data))}.jpg"
        with self._storage.incoming() as incoming:
            incoming.write_bytes(data)
            self._storage.save(incoming, name)
        return name

    async def _name(self, persona_id: UUID, name: str | None) -> str | None:
        """Record the new name (None: no avatar) and return the one before."""
        async with self._sessions.begin() as session:
            old = await session.scalar(
                select(AgentAvatarRow.name)
                .where(AgentAvatarRow.persona_id == persona_id)
                .with_for_update()
            )
            if name is None:
                await session.execute(
                    delete(AgentAvatarRow).where(
                        AgentAvatarRow.persona_id == persona_id
                    )
                )
            elif name != old:
                row = insert(AgentAvatarRow).values(persona_id=persona_id, name=name)
                await session.execute(
                    row.on_conflict_do_update(
                        index_elements=[AgentAvatarRow.persona_id],
                        set_={"name": name, "updated_at": row.excluded.updated_at},
                    )
                )
        return old

"""A spawned genial becomes part of the network (docs/plans/spawn-wiring.md, PR 5).

Two steps, both safe to repeat:

- **`import_genial`** (the end of the `finish` phase): the persona row, its files in the
  assets folder the posting pipeline reads, its voice clip, its place on the map and its
  avatar (kept private). The genial is *hidden*: `published_at` is NULL, so the API shows it
  to nobody but its owner, and `status` stays `paused`, so it has no schedule.
- **`publish_genial`** (when the owner approves its intro): `published_at` is set, the avatar
  becomes public, and the voice the spawn made is handed to the genial.

Never a voice approval: the one the spawner gave is for the spawn's `create-voice` job
only (ADR 0039). The genial gets the *voice id* that job made, and nothing more."""

import asyncio
import contextlib
import hashlib
import logging
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid5

from sqlalchemy import and_, delete, func, literal_column, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from genai_social.agents.reasoning.ports import PublicMedia
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.schemas.shared import ASSETS_ROOT
from genai_social.db.agent_tables import MediaVoiceRow, PersonaRow
from genai_social.db.engine import Sessions
from genai_social.db.personas import PERSONA_SCHEMA_VERSION
from genai_social.db.places import PostgresAgentPlaces
from genai_social.db.platform_tables import AgentAvatarRow, GenialPictureRow
from genai_social.db.spawn_queue import SpawnView
from genai_social.db.spawn_tables import (
    SpawnApprovalRow,
    SpawnMediaVoiceRow,
    SpawnRow,
)
from genai_social.media.frames import square_jpeg, whole_jpeg
from genai_social.media.storage import SCHEME, MediaStorage
from genai_social.places.gazetteer import gazetteer
from genai_social.spawn.run import SpawnRun

logger = logging.getLogger(__name__)

AVATAR_SIDE = 512
PICTURE_SIDE = 1280
"""The whole picture is at most this many pixels on a side (a phone shows it full screen)."""
ANGLE_LABELS = {
    "front_full": "Full length",
    "three_quarter": "Three-quarter",
    "side": "Side",
    "back": "Back",
}
FRONT = "front.png"


class SpawnImporter:
    def __init__(
        self,
        sessions: Sessions,
        assets_dir: Path,
        storage: MediaStorage,
        folder_of: Callable[[str], Path],
        places: PostgresAgentPlaces | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._assets = assets_dir
        self._storage = storage
        self._folder_of = folder_of
        self._places = places or PostgresAgentPlaces(sessions)
        self._clock = clock

    async def import_genial(self, spawn: SpawnView, run: SpawnRun) -> UUID:
        persona = run.persona
        await asyncio.to_thread(self._files, run)
        await self._persona(persona, spawn, run)
        await self._avatar(persona)
        await self._pictures(persona, run)
        await self._place(persona, run)
        return persona.core.id

    # --- The files: where the posting pipeline reads them ---

    def _files(self, run: SpawnRun) -> None:
        handle = run.persona.core.handle
        source = self._folder_of(run.run_id) / ASSETS_ROOT / handle
        target = self._assets / ASSETS_ROOT / handle
        target.mkdir(parents=True, exist_ok=True)
        for file in sorted(source.glob("*")):
            if file.is_file():
                shutil.copyfile(file, target / file.name)

    # --- The persona row ---

    async def _persona(self, persona: Persona, spawn: SpawnView, run: SpawnRun) -> None:
        """Written with `published_at` NULL from the first statement: there is never a
        moment when the API could show it. Owner and credit, and what only the owner sees
        (`data["spawn"]`, read by `GET /me/genials`), are set with it."""
        data = persona.model_dump(mode="json")
        form = spawn.form or {}
        data["spawn"] = {
            "personality": str(form.get("personality", ""))[:400],
            "story_start": str(form.get("story", ""))[:400],
        }
        values = {
            "handle": persona.core.handle,
            "status": "paused",  # until the owner approves the intro (publish_genial)
            "archetype": persona.core.archetype,
            "data": data,
            "schema_version": PERSONA_SCHEMA_VERSION,
            "owner_user_id": spawn.user_id,
            "owner_show_credit": spawn.show_credit,
        }
        statement = insert(PersonaRow).values(
            id=persona.core.id, published_at=None, **values
        )
        statement = statement.on_conflict_do_update(
            index_elements=[PersonaRow.id],
            set_=values,  # never `published_at`
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

    # --- The avatar: made now, public at the approval ---

    async def _avatar(self, persona: Persona) -> None:
        front = self._assets / ASSETS_ROOT / persona.core.handle / FRONT
        data = await asyncio.to_thread(square_jpeg, front, AVATAR_SIDE, from_top=True)
        name = f"{uuid5(persona.core.id, hashlib.sha256(data).hexdigest())}.jpg"
        with self._storage.incoming() as incoming:
            incoming.write_bytes(data)
            self._storage.save(incoming, name)
        row = insert(AgentAvatarRow).values(persona_id=persona.core.id, name=name)
        async with self._sessions.begin() as session:
            await session.execute(
                row.on_conflict_do_update(
                    index_elements=[AgentAvatarRow.persona_id],
                    set_={"name": name, "updated_at": row.excluded.updated_at},
                )
            )
        await self.make_picture(persona)

    async def make_picture(self, persona: Persona) -> str:
        """The genial's WHOLE picture, for the large view of its profile (the avatar stays the
        square crop, for small round avatars): its chosen look, scaled down and encoded again,
        in our storage and named in `agent_avatars.picture_name`. Public at the approval, with
        the avatar. Safe to repeat. Returns its name."""
        front = self._assets / ASSETS_ROOT / persona.core.handle / FRONT
        data = await asyncio.to_thread(whole_jpeg, front, PICTURE_SIDE)
        name = f"{uuid5(persona.core.id, 'picture-' + hashlib.sha256(data).hexdigest())}.jpg"
        with self._storage.incoming() as incoming:
            incoming.write_bytes(data)
            self._storage.save(incoming, name)
        async with self._sessions.begin() as session:
            await session.execute(
                update(AgentAvatarRow)
                .where(AgentAvatarRow.persona_id == persona.core.id)
                .values(picture_name=name)
            )
        return name

    # --- The owner's whole pictures: the look, then the angles ---

    async def _pictures(self, persona: Persona, run: SpawnRun) -> None:
        """What `GET /me/genials` shows the owner as `angles`, from the moment the genial exists:
        the chosen look whole, then the angles in turning order (private files, shown through
        links that last ten minutes). Safe to repeat: it replaces them."""
        rows: list[tuple[str, str]] = []
        picked = next((look for look in run.looks if look.index == run.picked), None)
        if picked is not None:
            rows.append(("Front", picked.media_uri))
        rows += [
            (
                ANGLE_LABELS.get(angle.name, angle.name.replace("_", " ").capitalize()),
                angle.media_uri,
            )
            for angle in run.angles
        ]
        async with self._sessions.begin() as session:
            await session.execute(
                delete(GenialPictureRow).where(
                    GenialPictureRow.persona_id == persona.core.id
                )
            )
            for position, (label, uri) in enumerate(rows):
                session.add(
                    GenialPictureRow(
                        persona_id=persona.core.id,
                        position=position,
                        label=label[:40],
                        media_uri=uri,
                    )
                )

    # --- The place: a city or a country, never more precise ---

    async def _place(self, persona: Persona, run: SpawnRun) -> None:
        city = run.form.city
        # The city as the app's search names it ("Tokyo, Japan") says its own country; the
        # persona's is the fallback for a bare name.
        country = persona.core.location.country if persona.core.location else None
        place = gazetteer().resolve(city) or gazetteer().resolve(city, country)
        if place is not None:
            if (
                place.city is None
            ):  # the pin is only the country: say so, to fix the lookup
                logger.warning(
                    "@%s: the home city %r matched no city: the pin is the country %s",
                    persona.core.handle,
                    city[:60],
                    place.country,
                )
            await self._places.save(persona.core.id, place, None, None)
        else:
            logger.warning(
                "@%s: the home city %r matched nothing: no pin",
                persona.core.handle,
                city[:60],
            )

    # --- The owner approved the intro ---

    async def publish_genial(self, persona_id: UUID, public: PublicMedia) -> bool:
        """The genial becomes visible. Safe to repeat. False if there was nothing to
        publish (the genial is archived, or already public)."""
        async with self._sessions.begin() as session:
            done = await session.execute(
                update(PersonaRow)
                .where(
                    PersonaRow.id == persona_id,
                    PersonaRow.published_at.is_(None),
                    PersonaRow.archived_at.is_(None),
                )
                # Active from here: its daily life runs, and its posts follow what it is
                # entitled to (ADR 0043).
                .values(
                    published_at=self._clock(),
                    status="active",
                    # The persona file (what `get` loads and schedules read) says it too:
                    # it said "paused" until here, which paused the reply schedules.
                    data=func.jsonb_set(
                        PersonaRow.data,
                        literal_column("'{core,status}'::text[]"),
                        literal_column("'\"active\"'::jsonb"),
                    ),
                )
            )
            names = (
                await session.execute(
                    select(AgentAvatarRow.name, AgentAvatarRow.picture_name).where(
                        AgentAvatarRow.persona_id == persona_id
                    )
                )
            ).one_or_none()
            await self._hand_over_voice(session, persona_id)
        for name in (
            names or ()
        ):  # the avatar, and the whole picture: a failure is repaired
            if name is not None:  # by the media sync
                with contextlib.suppress(Exception):
                    await public.publish(f"{SCHEME}{name}")
        return bool(done.rowcount)  # type: ignore[attr-defined]

    async def _hand_over_voice(self, session: AsyncSession, persona_id: UUID) -> None:
        """The provider's voice the spawn made becomes the genial's (the voice id only: no
        approval is handed over, so no second voice can be made from the same sample)."""
        made = await session.scalars(
            select(SpawnMediaVoiceRow)
            .join(
                SpawnApprovalRow,
                and_(
                    SpawnApprovalRow.provider == SpawnMediaVoiceRow.provider,
                    SpawnApprovalRow.clip_sha256 == SpawnMediaVoiceRow.clip_sha256,
                ),
            )
            .join(SpawnRow, SpawnRow.id == SpawnApprovalRow.spawn_id)
            .where(SpawnRow.persona_id == persona_id)
        )
        for voice in made:
            await session.execute(
                insert(MediaVoiceRow)
                .values(
                    provider=voice.provider,
                    clip_sha256=voice.clip_sha256,
                    voice_id=voice.voice_id,
                )
                .on_conflict_do_nothing()
            )

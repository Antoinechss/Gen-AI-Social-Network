"""The whole pictures of the genials made before they existed, from a terminal (the owner's own
tool; free: it only re-encodes a file we already have and puts it in our buckets):

    python -m genai_social.spawn.pictures            # which spawned genials have no whole picture
    python -m genai_social.spawn.pictures --go       # make them (and publish those that are public)

A spawned genial made now gets its whole picture when it is imported and public at the owner's
approval (`SpawnImporter.make_picture`); the large view of the profile of one made earlier shows
the square avatar until this has run. Safe to repeat."""

import argparse
import asyncio
import logging
import sys
from collections.abc import Callable, Sequence

from sqlalchemy import select

from genai_social.agents.reasoning.ports import PublicMedia
from genai_social.db.agent_tables import PersonaRow
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform_tables import AgentAvatarRow
from genai_social.media.storage import SCHEME
from genai_social.settings import get_settings
from genai_social.spawn.importing import SpawnImporter

logger = logging.getLogger(__name__)


async def run(
    sessions: Sessions,
    importer: SpawnImporter,
    public: PublicMedia,
    argv: Sequence[str],
    out: Callable[[str], None] = print,
) -> int:
    parser = argparse.ArgumentParser(prog="spawn.pictures", description=__doc__)
    parser.add_argument("--go", action="store_true", help="make them")
    args = parser.parse_args(argv)
    async with sessions() as session:
        waiting = (
            await session.execute(
                select(PersonaRow.id, PersonaRow.handle, PersonaRow.published_at)
                .join(AgentAvatarRow, AgentAvatarRow.persona_id == PersonaRow.id)
                .where(
                    PersonaRow.owner_user_id.is_not(None),
                    AgentAvatarRow.picture_name.is_(None),
                )
                .order_by(PersonaRow.handle)
            )
        ).all()
    if not waiting:
        out("every spawned genial has its whole picture")
        return 0
    for _, handle, published in waiting:
        out(f"  @{handle}: no whole picture ({'public' if published else 'hidden'})")
    if not args.go:
        out("Nothing was made. Add --go to make them.")
        return 0
    repository = PostgresPersonaRepository(sessions)
    failed = 0
    for persona_id, handle, published in waiting:
        try:
            name = await importer.make_picture(await repository.get(persona_id))
            if published is not None:
                await public.publish(f"{SCHEME}{name}")
            out(
                f"made @{handle}'s whole picture"
                + (" and published it" if published else "")
            )
        except Exception as exc:  # noqa: BLE001  (one genial's missing file must not stop the others)
            failed += 1
            logger.error("@%s: no whole picture (%s)", handle, type(exc).__name__)
            out(
                f"@{handle}: it could not be made ({type(exc).__name__}); its front.png is missing?"
            )
    return 1 if failed else 0


async def main() -> int:
    from genai_social.container import build_public_media, build_storage
    from genai_social.spawn.pg_store import PostgresSpawnStore

    settings = get_settings()
    engine = create_engine(settings.database_url)
    try:
        sessions = create_sessions(engine)
        storage = build_storage(settings)
        store = PostgresSpawnStore(sessions, settings.spawn_dir)
        importer = SpawnImporter(sessions, settings.assets_dir, storage, store.folder)
        public = build_public_media(settings, sessions, storage)
        return await run(sessions, importer, public, sys.argv[1:])
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

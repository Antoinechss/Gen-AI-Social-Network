"""PostgresPublicMediaIndex: which files are in the public bucket
(platform.public_media), and which published posts show."""

from sqlalchemy import delete, exists, func, literal, select
from sqlalchemy.dialects.postgresql import insert

from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import PostRow, PublicMediaRow
from genai_social.media.publishing import PublicFile
from genai_social.media.storage import SCHEME

_NAME_IN_URI = func.substr(PostRow.media_uri, len(SCHEME) + 1)


class PostgresPublicMediaIndex:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def published(self) -> frozenset[str]:
        """The names of our files that published posts show."""
        query = select(_NAME_IN_URI).where(
            PostRow.status == "published", PostRow.media_uri.startswith(SCHEME)
        )
        async with self._sessions() as session:
            return frozenset(await session.scalars(query))

    async def is_published(self, name: str) -> bool:
        query = select(
            exists().where(
                PostRow.status == "published", PostRow.media_uri == f"{SCHEME}{name}"
            )
        )
        async with self._sessions() as session:
            return bool(await session.scalar(query))

    async def listed(self) -> frozenset[str]:
        async with self._sessions() as session:
            return frozenset(await session.scalars(select(PublicMediaRow.name)))

    async def add(self, file: PublicFile) -> bool:
        """List the file, only while a published post shows it. False otherwise."""
        shown = exists().where(
            PostRow.status == "published",
            PostRow.media_uri == f"{SCHEME}{file.name}",
        )
        row = select(
            literal(file.name),
            literal(file.aspect_ratio),
            literal(file.duration_s, PublicMediaRow.duration_s.type),
        ).where(shown)
        statement = insert(PublicMediaRow).from_select(
            ["name", "aspect_ratio", "duration_s"], row
        )
        upsert = statement.on_conflict_do_update(
            index_elements=[PublicMediaRow.name],
            set_={
                "aspect_ratio": statement.excluded.aspect_ratio,
                "duration_s": statement.excluded.duration_s,
            },
        ).returning(PublicMediaRow.name)
        async with self._sessions.begin() as session:
            return await session.scalar(upsert) is not None

    async def remove(self, name: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                delete(PublicMediaRow).where(PublicMediaRow.name == name)
            )

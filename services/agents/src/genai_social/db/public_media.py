"""PostgresPublicMediaIndex: which files are in the public bucket
(platform.public_media), and which are to be public: the files published posts show, and
agents' avatars."""

from sqlalchemy import ColumnElement, delete, exists, func, literal, or_, select
from sqlalchemy.dialects.postgresql import insert

from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import AgentAvatarRow, PostRow, PublicMediaRow
from genai_social.media.publishing import PublicFile
from genai_social.media.storage import SCHEME

_NAME_IN_URI = func.substr(PostRow.media_uri, len(SCHEME) + 1)


def shows(uri: str) -> ColumnElement[bool]:
    """Whether a post has this file, as its media or one of its photos."""
    return or_(PostRow.media_uri == uri, PostRow.more_media_uris.contains([uri]))


def _shown(name: str) -> ColumnElement[bool]:
    post = exists().where(PostRow.status == "published", shows(f"{SCHEME}{name}"))
    return or_(
        post,
        exists().where(AgentAvatarRow.name == name),
        exists().where(AgentAvatarRow.picture_name == name),
    )


class PostgresPublicMediaIndex:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def published(self) -> frozenset[str]:
        """The names of our files that are to be public."""
        posts = select(_NAME_IN_URI).where(
            PostRow.status == "published", PostRow.media_uri.startswith(SCHEME)
        )
        uri = func.unnest(PostRow.more_media_uris).label("uri")
        more = select(uri).where(PostRow.status == "published")
        async with self._sessions() as session:
            slides = frozenset(
                u.removeprefix(SCHEME)
                for u in await session.scalars(more)
                if u.startswith(SCHEME)
            )
            return (
                slides
                | frozenset(await session.scalars(posts))
                | frozenset(await session.scalars(select(AgentAvatarRow.name)))
                | frozenset(
                    await session.scalars(
                        select(AgentAvatarRow.picture_name).where(
                            AgentAvatarRow.picture_name.is_not(None)
                        )
                    )
                )
            )

    async def is_published(self, name: str) -> bool:
        async with self._sessions() as session:
            return bool(await session.scalar(select(_shown(name))))

    async def listed(self) -> frozenset[str]:
        async with self._sessions() as session:
            return frozenset(await session.scalars(select(PublicMediaRow.name)))

    async def add(self, file: PublicFile) -> bool:
        """List the file, only while it is still to be public. False otherwise."""
        row = select(
            literal(file.name),
            literal(file.aspect_ratio),
            literal(file.duration_s, PublicMediaRow.duration_s.type),
            literal(file.width, PublicMediaRow.width.type),
            literal(file.height, PublicMediaRow.height.type),
        ).where(_shown(file.name))
        statement = insert(PublicMediaRow).from_select(
            ["name", "aspect_ratio", "duration_s", "width", "height"], row
        )
        upsert = statement.on_conflict_do_update(
            index_elements=[PublicMediaRow.name],
            set_={
                "aspect_ratio": statement.excluded.aspect_ratio,
                "duration_s": statement.excluded.duration_s,
                "width": statement.excluded.width,
                "height": statement.excluded.height,
            },
        ).returning(PublicMediaRow.name)
        async with self._sessions.begin() as session:
            return await session.scalar(upsert) is not None

    async def remove(self, name: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                delete(PublicMediaRow).where(PublicMediaRow.name == name)
            )

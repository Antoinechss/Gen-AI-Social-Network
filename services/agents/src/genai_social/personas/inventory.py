"""What the database and the buckets hold for some genials: the common ground of `personas
export` and `personas purge` (ADR 0047). Read only.

Tables are found, not listed: every table of the `agent` and `platform` schemas with a
`persona_id` column belongs to a genial, so a table added later is exported and purged too.
(`platform.agent_relationships` also has `other_id`: the genials that others have views of.)
"""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import text

from genai_social.agents.schemas.shared import ASSETS_ROOT
from genai_social.db.engine import Sessions
from genai_social.media.storage import MediaStorage, NotOurMedia, media_name

SCHEMAS = ("agent", "platform")
SECOND_KEYS = {"platform.agent_relationships": "other_id"}
"""Tables that point at a genial through another column too."""
PERSONAS_TABLE = "agent.personas"
PRIVATE_COLUMNS = frozenset({"user_id", "owner_user_id", "device_id"})
"""Never exported: they say who a person is. Their rows are exported without them."""
UNSTABLE = ("platform.post_metrics",)
"""Tables that keep changing for a genial that is archived (the metrics keep snapshotting
its posts), so their counts are not compared."""


class InventoryError(RuntimeError):
    pass


@dataclass(frozen=True)
class Table:
    name: str
    """`schema.table`."""
    columns: tuple[str, ...]
    """What is exported: no vectors, nothing that identifies a person."""
    keys: tuple[str, ...]
    """The columns that hold a genial's id."""

    def where(self) -> str:
        return " OR ".join(f"{key} = :id" for key in self.keys)


@dataclass(frozen=True)
class MediaRef:
    name: str
    role: str
    """post, slide, job or avatar."""
    post_id: UUID | None = None


@dataclass
class Inventory:
    handle: str
    persona_id: UUID
    archived: bool
    owned: bool
    """A person's genial (spawned): never purged."""
    posts: int = 0
    published: int = 0
    comments_on_posts: int = 0
    comments_by_genial: int = 0
    media: tuple[MediaRef, ...] = ()
    tables: dict[str, int] = field(default_factory=dict)
    assets: tuple[str, ...] = ()

    @property
    def media_names(self) -> tuple[str, ...]:
        return tuple(sorted({ref.name for ref in self.media}))

    def essential(self) -> dict[str, Any]:
        """What must be the same at purge time as at export time: if a post or a comment
        appeared or went since, the export is stale."""
        digest = hashlib.sha256("\n".join(self.media_names).encode()).hexdigest()
        return {
            "persona_id": str(self.persona_id),
            "posts": self.posts,
            "comments_on_posts": self.comments_on_posts,
            "comments_by_genial": self.comments_by_genial,
            "media_files": len(self.media_names),
            "media_sha256": digest,
        }


async def tables(sessions: Sessions) -> tuple[Table, ...]:
    """Every table that has a genial's id, with the columns that may be exported."""
    query = text(
        "SELECT c.table_schema, c.table_name, c.column_name, c.udt_name "
        "FROM information_schema.columns c "
        "JOIN information_schema.tables t USING (table_schema, table_name) "
        "WHERE c.table_schema = ANY(:schemas) AND t.table_type = 'BASE TABLE' "
        "ORDER BY 1, 2, c.ordinal_position"
    )
    async with sessions() as session:
        rows = (await session.execute(query, {"schemas": list(SCHEMAS)})).all()
    columns: dict[str, list[tuple[str, str]]] = {}
    for schema, table, column, udt in rows:
        columns.setdefault(f"{schema}.{table}", []).append((column, udt))
    found = []
    for name, cols in columns.items():
        names = {c for c, _ in cols}
        keys = tuple(
            key
            for key in ("persona_id", SECOND_KEYS.get(name, ""))
            if key and key in names
        )
        if name == PERSONAS_TABLE:
            keys = ("id",)
        if not keys:
            continue
        kept = tuple(
            c for c, udt in cols if c not in PRIVATE_COLUMNS and udt != "vector"
        )
        found.append(Table(name, kept, keys))
    return tuple(found)


async def gather(
    sessions: Sessions,
    handles: Iterable[str],
    *,
    assets_dir: Path | None = None,
) -> list[Inventory]:
    """The inventory of each handle, in the order given. Raises InventoryError for a handle
    that isn't a genial."""
    wanted = list(dict.fromkeys(handles))
    all_tables = await tables(sessions)
    found = []
    async with sessions() as session:
        known = set(
            await session.scalars(
                text("SELECT handle FROM agent.personas WHERE handle = ANY(:h)"),
                {"h": wanted},
            )
        )
        if missing := [h for h in wanted if h not in known]:
            raise InventoryError(f"no such genial: {', '.join(missing)}")
        for handle in wanted:
            row = (
                await session.execute(
                    text(
                        "SELECT p.id, p.archived_at IS NOT NULL, "
                        "p.owner_user_id IS NOT NULL OR EXISTS ("
                        "SELECT 1 FROM platform.spawns s WHERE s.persona_id = p.id) "
                        "FROM agent.personas p WHERE p.handle = :handle"
                    ),
                    {"handle": handle},
                )
            ).first()
            if row is None:
                raise InventoryError(f"no such genial: {handle}")
            inv = Inventory(handle, row[0], bool(row[1]), bool(row[2]))
            await _fill(session, inv, all_tables)
            found.append(inv)
    for inv in found:
        if assets_dir is not None:
            inv.assets = assets(assets_dir, inv.handle)
    return found


async def _fill(session: Any, inv: Inventory, all_tables: tuple[Table, ...]) -> None:
    ident = {"id": inv.persona_id}
    scalar = (
        await session.execute(
            text(
                "SELECT count(*), count(*) FILTER (WHERE status = 'published') "
                "FROM platform.posts WHERE persona_id = :id"
            ),
            ident,
        )
    ).one()
    inv.posts, inv.published = int(scalar[0]), int(scalar[1])
    inv.comments_on_posts = int(
        await session.scalar(
            text(
                "SELECT count(*) FROM platform.comments c "
                "JOIN platform.posts p ON p.id = c.post_id WHERE p.persona_id = :id"
            ),
            ident,
        )
        or 0
    )
    inv.comments_by_genial = int(
        await session.scalar(
            text(
                "SELECT count(*) FROM platform.comments "
                "WHERE author_is_agent AND author_handle = :handle"
            ),
            {"handle": inv.handle},
        )
        or 0
    )
    for table in all_tables:
        inv.tables[table.name] = int(
            await session.scalar(
                text(f"SELECT count(*) FROM {table.name} WHERE {table.where()}"), ident
            )
            or 0
        )
    inv.media = await _media(session, inv.persona_id)


async def _media(session: Any, persona_id: UUID) -> tuple[MediaRef, ...]:
    """Every file of our private bucket that belongs to the genial, whatever became of
    its post (rejected posts and failed jobs left files too)."""
    ident = {"id": persona_id}
    refs: dict[str, MediaRef] = {}

    def add(uri: str | None, role: str, post_id: UUID | None = None) -> None:
        name = media_name(uri or "")
        if name is not None and name not in refs:
            refs[name] = MediaRef(name, role, post_id)

    posts = await session.execute(
        text(
            "SELECT id, media_uri, more_media_uris FROM platform.posts "
            "WHERE persona_id = :id ORDER BY created_at, id"
        ),
        ident,
    )
    for post_id, uri, more in posts:
        add(uri, "post", post_id)
        for slide in more:
            add(slide, "slide", post_id)
    jobs = await session.execute(
        text(
            "SELECT media_uri FROM agent.media_jobs WHERE persona_id = :id "
            "AND media_uri IS NOT NULL ORDER BY started_at, call_id"
        ),
        ident,
    )
    for (uri,) in jobs:
        add(uri, "job")
    avatar = await session.scalar(
        text("SELECT name FROM platform.agent_avatars WHERE persona_id = :id"), ident
    )
    if avatar:
        add(f"media://{avatar}", "avatar")
    return tuple(refs.values())


def assets(assets_dir: Path, handle: str) -> tuple[str, ...]:
    """The files in assets/personas/<handle>/ (references, voice clip, avatar source)."""
    folder = assets_dir / ASSETS_ROOT / handle
    if not folder.is_dir():
        return ()
    return tuple(
        sorted(
            str(path.relative_to(folder))
            for path in folder.rglob("*")
            if path.is_file()
        )
    )


def media_size(storage: MediaStorage, name: str) -> int | None:
    """The size of a stored file; None if it is not there."""
    metadata = getattr(storage, "metadata", None)
    try:
        if metadata is not None:
            found = metadata(name)
            return None if found is None else int(found[0])
        return storage.path(f"media://{name}").stat().st_size
    except NotOurMedia:
        return None


async def shared_media(
    sessions: Sessions, inventories: Iterable[Inventory]
) -> dict[str, str]:
    """Files of these genials that another genial's post or job also uses: {name: who}.
    There should be none (names are made per generation); a purge refuses if there are."""
    ours = list(inventories)
    ids = [inv.persona_id for inv in ours]
    uris = [f"media://{name}" for inv in ours for name in inv.media_names]
    if not uris:
        return {}
    async with sessions() as session:
        rows = (
            await session.execute(
                text(
                    "SELECT p.handle, x.uri FROM agent.personas p JOIN ("
                    " SELECT persona_id, media_uri AS uri FROM platform.posts"
                    "  WHERE media_uri = ANY(:uris)"
                    " UNION SELECT persona_id, unnest(more_media_uris) FROM platform.posts"
                    "  WHERE more_media_uris && :uris"
                    " UNION SELECT persona_id, media_uri FROM agent.media_jobs"
                    "  WHERE media_uri = ANY(:uris)"
                    ") x ON x.persona_id = p.id "
                    "WHERE p.id <> ALL(:ids) AND x.uri = ANY(:uris)"
                ),
                {"uris": uris, "ids": ids},
            )
        ).all()
    return {str(uri).removeprefix("media://"): str(handle) for handle, uri in rows}

"""Archiving genials: reversible, and nothing is deleted (migration 0033).

An archived genial's profile, posts and comments leave the app and the API's public lists,
and its schedules stop. Its rows stay (the database, the media in the bucket), and so does
its handle, which nobody else can take. `unarchive` brings everything back.

The state is `agent.personas.archived_*`, outside the persona JSON, so that `personas
sync` never undoes it."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, text, update

from genai_social.db.agent_tables import PersonaRow
from genai_social.db.engine import Sessions


class ArchiveError(RuntimeError):
    pass


@dataclass(frozen=True)
class Target:
    handle: str
    persona_id: UUID
    archived_at: datetime | None
    archived_by: str | None
    reason: str | None
    posts: int
    """Published posts, which the API stops showing."""
    comments: int
    """The genial's own comments, which it stops showing."""


async def targets(sessions: Sessions, handles: Iterable[str]) -> list[Target]:
    """What the handles are now. Raises ArchiveError for a handle that isn't a persona."""
    wanted = list(dict.fromkeys(handles))
    async with sessions() as session:
        rows = (
            await session.scalars(
                select(PersonaRow).where(PersonaRow.handle.in_(wanted))
            )
        ).all()
        found = {row.handle: row for row in rows}
        if missing := [h for h in wanted if h not in found]:
            raise ArchiveError(f"no such genial: {', '.join(missing)}")
        found_targets = []
        for handle in wanted:
            row = found[handle]
            posts = await session.scalar(
                text(
                    "SELECT count(*) FROM platform.posts "
                    "WHERE persona_id = :id AND status = 'published'"
                ),
                {"id": row.id},
            )
            comments = await session.scalar(
                text(
                    "SELECT count(*) FROM platform.comments "
                    "WHERE author_is_agent AND author_handle = :handle"
                ),
                {"handle": handle},
            )
            found_targets.append(
                Target(
                    handle,
                    row.id,
                    row.archived_at,
                    row.archived_by,
                    row.archived_reason,
                    int(posts or 0),
                    int(comments or 0),
                )
            )
        return found_targets


async def archived_personas(sessions: Sessions) -> frozenset[UUID]:
    """Every archived genial: its schedules stay paused, like an admin pause's."""
    async with sessions() as session:
        return frozenset(
            await session.scalars(
                select(PersonaRow.id).where(PersonaRow.archived_at.is_not(None))
            )
        )


async def set_archived(
    sessions: Sessions, handles: Iterable[str], reason: str, by: str
) -> int:
    """Archive the genials that aren't yet. Returns how many changed; repeating it
    keeps the first reason."""
    reason, by = reason.strip(), by.strip()
    if not reason or not by:
        raise ArchiveError("a reason and a name are required")
    statement = (
        update(PersonaRow)
        .where(PersonaRow.handle.in_(list(handles)), PersonaRow.archived_at.is_(None))
        .values(archived_at=datetime.now(UTC), archived_by=by, archived_reason=reason)
    )
    async with sessions.begin() as session:
        result = await session.execute(statement)
        return int(getattr(result, "rowcount", 0) or 0)


async def clear_archived(sessions: Sessions, handles: Iterable[str]) -> int:
    statement = (
        update(PersonaRow)
        .where(
            PersonaRow.handle.in_(list(handles)), PersonaRow.archived_at.is_not(None)
        )
        .values(archived_at=None, archived_by=None, archived_reason=None)
    )
    async with sessions.begin() as session:
        result = await session.execute(statement)
        return int(getattr(result, "rowcount", 0) or 0)


def describe(
    found: Iterable[Target], *, archiving: bool, out: Callable[[str], None]
) -> None:
    for target in found:
        already = target.archived_at is not None
        if archiving:
            state = "already archived" if already else "to archive"
        else:
            state = "to restore" if already else "not archived"
        out(
            f"  @{target.handle}: {state}; {target.posts} published post(s) and "
            f"{target.comments} comment(s) {'leave' if archiving else 'come back to'} "
            "the app and the API"
        )

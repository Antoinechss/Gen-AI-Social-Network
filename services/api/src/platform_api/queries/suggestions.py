"""Suggested genials: the public list, votes, and the author's own (spawn a genial).

Only `listed`, `approved` and `spawned` suggestions are public. One by a user the viewer
blocked, or who blocked the viewer, doesn't exist for them. Nothing here is ever read by
the agents."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field
from sqlalchemy import Row, Select, and_, delete, exists, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from platform_api import schemas
from platform_api.context import Context, UserContext
from platform_api.moderation.service import SuggestionVerdict
from platform_api.pagination import Cursor, PageParams, page_by_time
from platform_api.problems import Problem, account_too_new, not_found, rate_limited
from platform_api.queries.agents import (
    avatar_columns,
    core_field,
    owner_columns,
    owner_of,
    summary,
)
from platform_api.queries.blocks import not_blocked
from platform_api.queries.comments import public_user
from platform_api.tables import (
    PersonaRow,
    SuggestionAttemptRow,
    SuggestionRow,
    SuggestionVoteRow,
    UserRow,
)

PUBLIC = ("listed", "approved", "spawned")
DAY = timedelta(days=1)

VOTES = (
    select(func.count())
    .select_from(SuggestionVoteRow)
    .where(SuggestionVoteRow.suggestion_id == SuggestionRow.id)
    .correlate(SuggestionRow)
    .scalar_subquery()
)


def _select(user_id: UUID | None) -> Select[Any]:
    voted = (
        exists()
        .where(
            SuggestionVoteRow.suggestion_id == SuggestionRow.id,
            SuggestionVoteRow.user_id == user_id,
        )
        .correlate(SuggestionRow)
    )
    return (
        select(
            SuggestionRow,
            UserRow,
            VOTES.label("votes"),
            voted.label("voted"),
            PersonaRow.handle,
            core_field(PersonaRow, "display_name").label("display_name"),
            *avatar_columns(PersonaRow),
            *owner_columns(PersonaRow, user_id),
        )
        .join(UserRow, UserRow.id == SuggestionRow.user_id)
        .outerjoin(
            PersonaRow,
            and_(
                PersonaRow.id == SuggestionRow.persona_id,
                PersonaRow.archived_at.is_(None),
            ),
        )
    )


def _public(user_id: UUID | None) -> Select[Any]:
    return _select(user_id).where(
        SuggestionRow.status.in_(PUBLIC),
        not_blocked(SuggestionRow.user_id, user_id),
    )


def _fields(ctx: Context, row: Row[Any]) -> dict[str, Any]:
    found: SuggestionRow = row.SuggestionRow
    genial = None
    if found.status == "spawned" and row.handle is not None:
        genial = summary(
            ctx.media,
            row.handle,
            row.display_name,
            row.avatar,
            row.avatar_listed,
            owner_of(row),
        )
    return {
        "id": found.id,
        "name": found.name,
        "concept": found.concept,
        "niche": found.niche,
        "city": found.city,
        "author": public_user(row.UserRow),
        "votes": row.votes,
        "status": found.status,
        "genial": genial,
        "created_at": found.created_at,
        "viewer": (
            schemas.SuggestionViewerState(voted=row.voted) if ctx.user_id else None
        ),
    }


def _suggestion(ctx: Context, row: Row[Any]) -> schemas.Suggestion:
    return schemas.Suggestion(**_fields(ctx, row))


def _mine(ctx: Context, row: Row[Any]) -> schemas.MySuggestion:
    return schemas.MySuggestion(
        **_fields(ctx, row),
        show_credit=row.SuggestionRow.show_credit,
        rejection_reason=row.SuggestionRow.rejection_reason,
    )


class TopCursor(Cursor):
    votes: Annotated[int, Field(ge=0, le=2**31 - 1)]
    at: AwareDatetime
    id: UUID


async def list_public(
    ctx: Context, sort: Literal["top", "new"], page: PageParams
) -> schemas.Page[schemas.Suggestion]:
    query = _public(ctx.user_id)
    if sort == "new":
        rows, next_cursor = await page_by_time(
            ctx.session, query, SuggestionRow.created_at, SuggestionRow.id, page
        )
    else:
        key = (VOTES, SuggestionRow.created_at, SuggestionRow.id)
        if cursor := page.decode(TopCursor):
            query = query.where(tuple_(*key) < (cursor.votes, cursor.at, cursor.id))
        query = query.order_by(*(column.desc() for column in key))
        rows, next_cursor = page.cut(
            (await ctx.session.execute(query.limit(page.limit + 1))).all(),
            lambda row: TopCursor(
                votes=row.votes,
                at=row.SuggestionRow.created_at,
                id=row.SuggestionRow.id,
            ),
        )
    return schemas.Page(
        items=[_suggestion(ctx, row) for row in rows], next_cursor=next_cursor
    )


async def list_mine(
    ctx: UserContext, page: PageParams
) -> schemas.Page[schemas.MySuggestion]:
    query = _select(ctx.me).where(SuggestionRow.user_id == ctx.me)
    rows, next_cursor = await page_by_time(
        ctx.session, query, SuggestionRow.created_at, SuggestionRow.id, page
    )
    return schemas.Page(
        items=[_mine(ctx, row) for row in rows], next_cursor=next_cursor
    )


async def _get_mine(ctx: UserContext, suggestion_id: UUID) -> schemas.MySuggestion:
    query = _select(ctx.me).where(SuggestionRow.id == suggestion_id)
    return _mine(ctx, (await ctx.session.execute(query)).one())


async def reserve_attempt(
    sessions: async_sessionmaker[AsyncSession], user_id: UUID, per_day: int
) -> None:
    """Count a submission before its paid judgement, in a transaction of its own.
    Raises a 429 once the day's are used up."""
    now = datetime.now(UTC)
    async with sessions.begin() as session:
        # One at a time for a user, so that two at once can't both be the last.
        await session.execute(
            select(
                func.pg_advisory_xact_lock(
                    func.hashtextextended(f"suggestion{user_id}", 0)
                )
            )
        )
        await session.execute(
            delete(SuggestionAttemptRow).where(
                SuggestionAttemptRow.user_id == user_id,
                SuggestionAttemptRow.created_at < now - DAY,
            )
        )
        count, oldest = (
            await session.execute(
                select(func.count(), func.min(SuggestionAttemptRow.created_at)).where(
                    SuggestionAttemptRow.user_id == user_id
                )
            )
        ).one()
        if count >= per_day:
            raise rate_limited(max(1, int((oldest + DAY - now).total_seconds())))
        session.add(SuggestionAttemptRow(id=uuid4(), user_id=user_id))


async def create(
    ctx: UserContext,
    request: schemas.CreateSuggestionRequest,
    verdict: SuggestionVerdict,
) -> schemas.MySuggestion:
    suggestion_id = uuid4()
    await ctx.session.execute(
        insert(SuggestionRow).values(
            id=suggestion_id,
            user_id=ctx.me,
            name=request.name,
            concept=request.concept,
            niche=request.niche,
            city=request.city or None,
            status=verdict.status,
            categories=list(verdict.categories),
            show_credit=request.show_credit is not False,
        )
    )
    return await _get_mine(ctx, suggestion_id)


async def _owned(ctx: UserContext, suggestion_id: UUID) -> SuggestionRow:
    """The caller's own, locked. Someone else's public one is a 403; any other, 404."""
    row = await ctx.session.scalar(
        select(SuggestionRow).where(SuggestionRow.id == suggestion_id).with_for_update()
    )
    if row is not None and row.user_id == ctx.me:
        return row
    if row is None or not await _visible(ctx, suggestion_id):
        raise _missing()
    raise Problem(
        403, "not_owner", "Not the author", "Only its author can change a suggestion."
    )


def _missing() -> Problem:
    return not_found("No suggestion with this id.")


async def _visible(ctx: Context, suggestion_id: UUID) -> bool:
    query = _public(ctx.user_id).where(SuggestionRow.id == suggestion_id)
    return (await ctx.session.execute(query)).one_or_none() is not None


async def remove(ctx: UserContext, suggestion_id: UUID) -> None:
    await _owned(ctx, suggestion_id)
    await ctx.session.execute(
        delete(SuggestionRow).where(SuggestionRow.id == suggestion_id)
    )


async def set_credit(
    ctx: UserContext, suggestion_id: UUID, show: bool
) -> schemas.MySuggestion:
    row = await _owned(ctx, suggestion_id)
    row.show_credit = show
    await ctx.session.flush()
    return await _get_mine(ctx, suggestion_id)


async def set_vote(
    ctx: UserContext, suggestion_id: UUID, voted: bool, min_age_hours: int
) -> schemas.SuggestionVoteState:
    # Locked for reading: an admin's decision waits, and the status can't change.
    status = await ctx.session.scalar(
        select(SuggestionRow.status)
        .where(SuggestionRow.id == suggestion_id)
        .with_for_update(read=True, key_share=True)
    )
    if status is None or not await _visible(ctx, suggestion_id):
        raise _missing()
    if voted:
        if status != "listed":
            raise _missing()
        joined = await ctx.session.scalar(
            select(UserRow.created_at).where(UserRow.id == ctx.me)
        )
        if joined is None or joined > datetime.now(UTC) - timedelta(
            hours=min_age_hours
        ):
            raise account_too_new()
        await ctx.session.execute(
            insert(SuggestionVoteRow)
            .values(suggestion_id=suggestion_id, user_id=ctx.me)
            .on_conflict_do_nothing()
        )
    else:
        await ctx.session.execute(
            delete(SuggestionVoteRow).where(
                SuggestionVoteRow.suggestion_id == suggestion_id,
                SuggestionVoteRow.user_id == ctx.me,
            )
        )
    votes = await ctx.session.scalar(
        select(func.count())
        .select_from(SuggestionVoteRow)
        .where(SuggestionVoteRow.suggestion_id == suggestion_id)
    )
    return schemas.SuggestionVoteState(id=suggestion_id, voted=voted, votes=votes or 0)


async def require_reportable(ctx: UserContext, suggestion_id: UUID) -> UUID:
    """The author of a suggestion the caller can see."""
    query = _public(ctx.me).where(SuggestionRow.id == suggestion_id)
    row = (await ctx.session.execute(query)).one_or_none()
    if row is None:
        raise _missing()
    author: UUID = row.SuggestionRow.user_id
    return author

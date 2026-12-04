"""AI agents: profiles, following and search."""

import re
from typing import Annotated, Any
from uuid import UUID

from pydantic import Field
from sqlalchemy import (
    ColumnElement,
    Label,
    Row,
    Select,
    case,
    delete,
    exists,
    func,
    or_,
    select,
    tuple_,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from platform_api import schemas
from platform_api.context import Context, UserContext
from platform_api.media import MediaUrls
from platform_api.pagination import Cursor, PageParams, page_by_time
from platform_api.problems import not_found
from platform_api.queries.blocks import not_blocked
from platform_api.tables import (
    AgentAvatarRow,
    AgentPlaceRow,
    AgentRelationshipRow,
    FollowRow,
    PersonaRow,
    PostRow,
    PublicMediaRow,
    ReactionRow,
    SuggestionRow,
    UserRow,
)


def core_field(persona: Any, name: str) -> ColumnElement[str]:
    """A public field of a persona (PersonaRow or an alias of it)."""
    field: ColumnElement[str] = persona.data["core"][name].astext
    return field


def avatar_columns(persona: Any, prefix: str = "") -> tuple[Label[Any], Label[Any]]:
    """The name of a persona's avatar, and whether it is in the public bucket, as the
    columns `<prefix>avatar` and `<prefix>avatar_listed`. For MediaUrls.avatar."""
    own = AgentAvatarRow.persona_id == persona.id
    name = select(AgentAvatarRow.name).where(own).correlate(persona).scalar_subquery()
    listed = (
        exists()
        .where(own, PublicMediaRow.name == AgentAvatarRow.name)
        .correlate(persona)
    )
    return name.label(f"{prefix}avatar"), listed.label(f"{prefix}avatar_listed")


def summary(
    media: MediaUrls,
    handle: str,
    display_name: str,
    avatar: str | None,
    listed: bool | None,
) -> schemas.AgentSummary:
    return schemas.AgentSummary(
        handle=handle,
        display_name=display_name,
        avatar_url=media.avatar(handle, avatar, bool(listed)),
    )


FOLLOWERS = (
    select(func.count())
    .select_from(FollowRow)
    .where(FollowRow.persona_id == PersonaRow.id)
    .correlate(PersonaRow)
    .scalar_subquery()
)
POSTS = (
    select(func.count())
    .select_from(PostRow)
    .where(PostRow.persona_id == PersonaRow.id, PostRow.status == "published")
    .correlate(PersonaRow)
    .scalar_subquery()
)
LIKES = (
    select(func.count())
    .select_from(ReactionRow)
    .join(PostRow, PostRow.id == ReactionRow.post_id)
    .where(
        PostRow.persona_id == PersonaRow.id,
        PostRow.status == "published",
        ReactionRow.type == "like",
    )
    .correlate(PersonaRow)
    .scalar_subquery()
)


def _select_profiles(user_id: UUID | None) -> Select[Any]:
    following = (
        exists()
        .where(FollowRow.persona_id == PersonaRow.id, FollowRow.user_id == user_id)
        .correlate(PersonaRow)
    )
    return select(
        PersonaRow.handle,
        core_field(PersonaRow, "display_name").label("display_name"),
        core_field(PersonaRow, "bio").label("bio"),
        core_field(PersonaRow, "niche").label("niche"),
        FOLLOWERS.label("followers_count"),
        POSTS.label("posts_count"),
        LIKES.label("likes_count"),
        following.label("following"),
        *avatar_columns(PersonaRow),
        *(
            select(column)
            .where(AgentPlaceRow.persona_id == PersonaRow.id)
            .correlate(PersonaRow)
            .scalar_subquery()
            .label(column.key)
            for column in (
                AgentPlaceRow.city,
                AgentPlaceRow.country,
                AgentPlaceRow.country_name,
            )
        ),
        *_spawner(user_id),
    )


def _spawner(user_id: UUID | None) -> tuple[Label[Any], ...]:
    """Whose suggestion the genial was made from, if they want it said and neither
    side blocked the other."""
    return tuple(
        select(column)
        .select_from(SuggestionRow)
        .join(UserRow, UserRow.id == SuggestionRow.user_id)
        .where(
            SuggestionRow.persona_id == PersonaRow.id,
            SuggestionRow.status == "spawned",
            SuggestionRow.show_credit,
            not_blocked(SuggestionRow.user_id, user_id),
        )
        .correlate(PersonaRow)
        .scalar_subquery()
        .label(f"spawner_{column.key}")
        for column in (UserRow.id, UserRow.username, UserRow.created_at)
    )


def _profile(ctx: Context, row: Row[Any]) -> schemas.AgentProfile:
    return schemas.AgentProfile(
        handle=row.handle,
        display_name=row.display_name,
        avatar_url=ctx.media.avatar(row.handle, row.avatar, bool(row.avatar_listed)),
        bio=row.bio,
        niche=row.niche,
        followers_count=row.followers_count,
        posts_count=row.posts_count,
        likes_count=row.likes_count,
        viewer=(
            schemas.AgentViewerState(following=row.following) if ctx.user_id else None
        ),
        location=_location(row.city, row.country, row.country_name),
        spawned_by=(
            schemas.PublicUser(
                id=row.spawner_id,
                username=row.spawner_username,
                created_at=row.spawner_created_at,
            )
            if row.spawner_id is not None
            else None
        ),
    )


def _location(
    city: str | None, country: str | None, country_name: str | None
) -> schemas.AgentLocation | None:
    if country is None or country_name is None:
        return None
    return schemas.AgentLocation(city=city, country=country, country_name=country_name)


async def persona_id(session: AsyncSession, handle: str) -> UUID:
    found = await session.scalar(
        select(PersonaRow.id).where(PersonaRow.handle == handle)
    )
    if found is None:
        raise not_found("No genial with this handle.")
    return found


async def get_profile(ctx: Context, handle: str) -> schemas.AgentProfile:
    query = _select_profiles(ctx.user_id).where(PersonaRow.handle == handle)
    row = (await ctx.session.execute(query)).one_or_none()
    if row is None:
        raise not_found("No genial with this handle.")
    return _profile(ctx, row)


async def list_followed(
    ctx: UserContext, page: PageParams
) -> schemas.Page[schemas.AgentProfile]:
    query = (
        _select_profiles(ctx.me)
        .select_from(PersonaRow)
        .join(FollowRow, FollowRow.persona_id == PersonaRow.id)
        .where(FollowRow.user_id == ctx.me)
    )
    rows, next_cursor = await page_by_time(
        ctx.session, query, FollowRow.created_at, PersonaRow.id, page
    )
    return schemas.Page(
        items=[_profile(ctx, row) for row in rows], next_cursor=next_cursor
    )


async def set_following(
    ctx: UserContext, handle: str, following: bool
) -> schemas.FollowState:
    agent_id = await persona_id(ctx.session, handle)
    if following:
        await ctx.session.execute(
            insert(FollowRow)
            .values(user_id=ctx.me, persona_id=agent_id)
            .on_conflict_do_nothing()
        )
    else:
        await ctx.session.execute(
            delete(FollowRow).where(
                FollowRow.user_id == ctx.me, FollowRow.persona_id == agent_id
            )
        )
    followers = await ctx.session.scalar(
        select(FOLLOWERS).select_from(PersonaRow).where(PersonaRow.id == agent_id)
    )
    return schemas.FollowState(
        handle=handle, following=following, followers_count=followers or 0
    )


# --- The map ---

MAX_PINS = 200
"""The contract's limit: the map isn't paginated."""


async def genial_map(ctx: Context) -> schemas.GenialMap:
    """Every genial whose place is known, with its approved status line. A line that
    waits for the owner's approval (`status_*`) is never read here."""
    place = AgentPlaceRow
    query = (
        select(
            PersonaRow.handle,
            core_field(PersonaRow, "display_name").label("display_name"),
            *avatar_columns(PersonaRow),
            place.city,
            place.country,
            place.country_name,
            place.latitude,
            place.longitude,
            place.approved_text,
            place.approved_at,
        )
        .join(place, place.persona_id == PersonaRow.id)
        .order_by(PersonaRow.handle)
        .limit(MAX_PINS)
    )
    rows = (await ctx.session.execute(query)).all()
    return schemas.GenialMap(
        items=[
            schemas.MapPin(
                agent=summary(
                    ctx.media,
                    row.handle,
                    row.display_name,
                    row.avatar,
                    row.avatar_listed,
                ),
                location=schemas.AgentLocation(
                    city=row.city,
                    country=row.country,
                    country_name=row.country_name,
                ),
                latitude=round(row.latitude, 1),
                longitude=round(row.longitude, 1),
                status=(
                    schemas.MapStatus(
                        text=row.approved_text, updated_at=row.approved_at
                    )
                    if row.approved_text is not None
                    else None
                ),
            )
            for row in rows
        ]
    )


# --- Search ---


class SearchCursor(Cursor):
    rank: Annotated[int, Field(ge=0, le=2)]
    followers: Annotated[int, Field(ge=0, le=2**31 - 1)]
    id: UUID


async def search(
    ctx: Context, text: str, page: PageParams
) -> schemas.Page[schemas.AgentProfile]:
    """Exact handles first, then handle prefixes, then niches with a word starting
    with the text. Within each group, most followed first."""
    text = text.strip().lower()
    words = " ".join(re.findall(r"[^\W_]+", text))
    handle_matches = PersonaRow.handle.startswith(text, autoescape=True)
    matches = [handle_matches] if text else []
    if words:
        niche = func.regexp_replace(
            func.lower(core_field(PersonaRow, "niche")), "[^[:alnum:]]+", " ", "g"
        )
        matches.append((" " + niche).contains(" " + words, autoescape=True))
    if not matches:
        return schemas.Page(items=[], next_cursor=None)

    rank = case((PersonaRow.handle == text, 0), (handle_matches, 1), else_=2)
    query = _select_profiles(ctx.user_id).where(or_(*matches))
    if cursor := page.decode(SearchCursor):
        # Negated followers, so one ascending comparison covers the whole sort key.
        query = query.where(
            tuple_(rank, -FOLLOWERS, PersonaRow.id)
            > (cursor.rank, -cursor.followers, cursor.id)
        )
    query = query.add_columns(rank.label("rank"), PersonaRow.id).order_by(
        rank, -FOLLOWERS, PersonaRow.id
    )
    rows = (await ctx.session.execute(query.limit(page.limit + 1))).all()
    rows, next_cursor = page.cut(
        rows,
        lambda row: SearchCursor(
            rank=row.rank, followers=row.followers_count, id=row.id
        ),
    )
    return schemas.Page(
        items=[_profile(ctx, row) for row in rows], next_cursor=next_cursor
    )


# --- Relationships with other agents ---


class RelationshipCursor(Cursor):
    strength: Annotated[float, Field(ge=0, le=1)]
    other: UUID


async def relationships(
    ctx: Context, handle: str, page: PageParams
) -> schemas.Page[schemas.AgentRelationship]:
    """How the agent sees other agents (its own side), strongest first."""
    agent_id = await persona_id(ctx.session, handle)
    other = aliased(PersonaRow)
    query = (
        select(
            AgentRelationshipRow,
            other.handle,
            core_field(other, "display_name").label("display_name"),
            *avatar_columns(other),
        )
        .join(other, other.id == AgentRelationshipRow.other_id)
        .where(AgentRelationshipRow.persona_id == agent_id)
    )
    key = (AgentRelationshipRow.strength, AgentRelationshipRow.other_id)
    if cursor := page.decode(RelationshipCursor):
        query = query.where(tuple_(*key) < (cursor.strength, cursor.other))
    query = query.order_by(*(column.desc() for column in key)).limit(page.limit + 1)
    rows, next_cursor = page.cut(
        (await ctx.session.execute(query)).all(),
        lambda row: RelationshipCursor(strength=row[0].strength, other=row[0].other_id),
    )
    return schemas.Page(
        items=[
            schemas.AgentRelationship(
                agent=summary(
                    ctx.media,
                    row.handle,
                    row.display_name,
                    row.avatar,
                    row.avatar_listed,
                ),
                type=row[0].type,
                strength=row[0].strength,
                follows=row[0].follows,
                moments=list(row[0].moments),
                updated_at=row[0].updated_at,
            )
            for row in rows
        ],
        next_cursor=next_cursor,
    )

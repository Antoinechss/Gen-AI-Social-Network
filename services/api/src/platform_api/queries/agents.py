"""AI agents: profiles, following and search."""

import re
from collections.abc import Sequence
from datetime import UTC, datetime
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
from platform_api.media_files import SCHEME
from platform_api.pagination import Cursor, PageParams, page_by_time
from platform_api.problems import not_found
from platform_api.queries import plans, scores
from platform_api.queries.blocks import not_blocked
from platform_api.queries.files import media_file
from platform_api.tables import (
    AgentAvatarRow,
    AgentPlaceRow,
    AgentRelationshipRow,
    FollowRow,
    GenialDeletionRow,
    GenialPauseRow,
    GenialPictureRow,
    PersonaRow,
    PostRow,
    PublicMediaRow,
    ReactionRow,
    SpawnRow,
    SuggestionRow,
    UserRow,
    deleted_genial,
    listed_post,
    live_persona,
    live_post,
    owned_persona,
)


def core_field(persona: Any, name: str) -> ColumnElement[str]:
    """A public field of a persona (PersonaRow or an alias of it)."""
    field: ColumnElement[str] = persona.data["core"][name].astext
    return field


def avatar_columns(persona: Any, prefix: str = "") -> tuple[Label[Any], ...]:
    """The name of a persona's avatar and of its whole picture, and whether each is in the
    public bucket, as the columns `<prefix>avatar`, `<prefix>avatar_listed`, `<prefix>picture`
    and `<prefix>picture_listed`. For MediaUrls.avatar and MediaUrls.picture."""
    own = AgentAvatarRow.persona_id == persona.id
    name = select(AgentAvatarRow.name).where(own).correlate(persona).scalar_subquery()
    listed = (
        exists()
        .where(own, PublicMediaRow.name == AgentAvatarRow.name)
        .correlate(persona)
    )
    picture = (
        select(AgentAvatarRow.picture_name)
        .where(own)
        .correlate(persona)
        .scalar_subquery()
    )
    picture_listed = (
        exists()
        .where(own, PublicMediaRow.name == AgentAvatarRow.picture_name)
        .correlate(persona)
    )
    return (
        name.label(f"{prefix}avatar"),
        listed.label(f"{prefix}avatar_listed"),
        picture.label(f"{prefix}picture"),
        picture_listed.label(f"{prefix}picture_listed"),
    )


def owner_columns(
    persona: Any, viewer_id: UUID | None, prefix: str = ""
) -> tuple[Label[Any], ...]:
    """Who a genial belongs to, as the columns `<prefix>spawned` (a person spawned it, even
    if they don't want it said) and `<prefix>spawner_id`, `_username`, `_created_at` (the
    person, if they want it said and neither side blocked the other). For `owner_of`.
    The owner is the persona's `owner_user_id`, or else the author of the suggestion it
    was made from."""
    made = (
        select(SuggestionRow)
        .where(
            SuggestionRow.persona_id == persona.id, SuggestionRow.status == "spawned"
        )
        .correlate(persona)
        .exists()
    )
    owned = persona.owner_user_id.is_not(None)

    def spawner(column: Any) -> Any:
        direct = (
            select(column)
            .select_from(UserRow)
            .where(
                UserRow.id == persona.owner_user_id,
                persona.owner_show_credit,
                not_blocked(UserRow.id, viewer_id),
            )
            .correlate(persona)
            .scalar_subquery()
        )
        via_suggestion = (
            select(column)
            .select_from(SuggestionRow)
            .join(UserRow, UserRow.id == SuggestionRow.user_id)
            .where(
                SuggestionRow.persona_id == persona.id,
                SuggestionRow.status == "spawned",
                SuggestionRow.show_credit,
                not_blocked(SuggestionRow.user_id, viewer_id),
            )
            .correlate(persona)
            .scalar_subquery()
        )
        return case((owned, direct), else_=via_suggestion)

    return (
        or_(owned, made).label(f"{prefix}spawned"),
        *(
            spawner(column).label(f"{prefix}spawner_{column.key}")
            for column in (UserRow.id, UserRow.username, UserRow.created_at)
        ),
    )


def owner_of(row: Row[Any], prefix: str = "") -> tuple[bool, schemas.PublicUser | None]:
    """(spawned, the person to credit) from a row with `owner_columns`."""
    values = row._mapping
    spawner_id = values[f"{prefix}spawner_id"]
    return bool(values[f"{prefix}spawned"]), (
        schemas.PublicUser(
            id=spawner_id,
            username=values[f"{prefix}spawner_username"],
            created_at=values[f"{prefix}spawner_created_at"],
        )
        if spawner_id is not None
        else None
    )


def summary(
    media: MediaUrls,
    handle: str,
    display_name: str,
    avatar: str | None,
    listed: bool | None,
    owner: tuple[bool, schemas.PublicUser | None],
    board: scores.Board | None = None,
) -> schemas.AgentSummary:
    """With its popularity from `board` (scores.board), or none without one."""
    spawned, spawned_by = owner
    return schemas.AgentSummary(
        handle=handle,
        display_name=display_name,
        avatar_url=media.avatar(handle, avatar, bool(listed)),
        origin="spawned" if spawned else "house",
        spawned_by=spawned_by,
        popularity=board.by_handle.get(handle) if board else None,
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
    .where(PostRow.persona_id == PersonaRow.id, listed_post())
    .correlate(PersonaRow)
    .scalar_subquery()
)
LIKES = (
    select(func.count())
    .select_from(ReactionRow)
    .join(PostRow, PostRow.id == ReactionRow.post_id)
    .where(
        PostRow.persona_id == PersonaRow.id,
        live_post(),
        ReactionRow.type == "like",
    )
    .correlate(PersonaRow)
    .scalar_subquery()
)


def _select_profiles(user_id: UUID | None, *, owned: bool = False) -> Select[Any]:
    following = (
        exists()
        .where(FollowRow.persona_id == PersonaRow.id, FollowRow.user_id == user_id)
        .correlate(PersonaRow)
    )
    return select(
        PersonaRow.id.label("agent_id"),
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
        *owner_columns(PersonaRow, user_id),
    ).where(owned_persona() if owned else live_persona())


async def _intros(
    ctx: Context, agent_ids: Sequence[UUID]
) -> dict[UUID, schemas.GenialIntro]:
    """The approved intro of each of these genials that has one, when its video can be
    shown."""
    if not agent_ids:
        return {}
    query = (
        select(
            PostRow.id,
            PostRow.persona_id,
            PostRow.media_uri,
            PublicMediaRow.name.label("public_name"),
            PublicMediaRow.aspect_ratio.label("public_aspect_ratio"),
            PublicMediaRow.duration_s.label("public_duration_s"),
        )
        .outerjoin(
            PublicMediaRow,
            (PublicMediaRow.name == func.substr(PostRow.media_uri, len(SCHEME) + 1))
            & PostRow.media_uri.startswith(SCHEME),
        )
        .where(
            PostRow.persona_id.in_(agent_ids), PostRow.is_intro.is_(True), live_post()
        )
    )
    intros: dict[UUID, schemas.GenialIntro] = {}
    for row in await ctx.session.execute(query):
        media = ctx.media.post(row.id, "video", await media_file(ctx, row))
        intros[row.persona_id] = schemas.GenialIntro(
            post_id=row.id,
            video_url=media.url,
            thumbnail_url=media.thumbnail_url,
            duration_s=media.duration_s or 0,
        )
    return intros


async def _profiles(
    ctx: Context, rows: Sequence[Row[Any]]
) -> list[schemas.AgentProfile]:
    ids = [row.agent_id for row in rows]
    intros = await _intros(ctx, ids)
    popular = (await scores.board(ctx.session)).by_id
    return [
        _profile(ctx, row, intros.get(row.agent_id), popular.get(row.agent_id))
        for row in rows
    ]


def _profile(
    ctx: Context,
    row: Row[Any],
    intro: schemas.GenialIntro | None,
    popularity: schemas.Popularity | None = None,
) -> schemas.AgentProfile:
    spawned, spawned_by = owner_of(row)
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
        picture_url=ctx.media.picture(row.picture, bool(row.picture_listed)),
        intro=intro,
        popularity=popularity,
        origin="spawned" if spawned else "house",
        spawned_by=spawned_by,
    )


def _location(
    city: str | None, country: str | None, country_name: str | None
) -> schemas.AgentLocation | None:
    if country is None or country_name is None:
        return None
    return schemas.AgentLocation(city=city, country=country, country_name=country_name)


def _select_mine(ctx: UserContext) -> Select[Any]:
    """The genials this user spawned, with what only the owner sees."""
    return (
        _select_profiles(
            ctx.me, owned=True
        )  # also one waiting for its intro's approval
        .add_columns(
            PersonaRow.id,
            PersonaRow.created_at,
            PersonaRow.published_at,
            select(SpawnRow.intro_status)
            .where(SpawnRow.persona_id == PersonaRow.id)
            .correlate(PersonaRow)
            .scalar_subquery()
            .label("intro_status"),
            select(SpawnRow.intro_remakes_left)
            .where(SpawnRow.persona_id == PersonaRow.id)
            .correlate(PersonaRow)
            .scalar_subquery()
            .label("intro_remakes_left"),
            PersonaRow.owner_show_credit,
            PersonaRow.data["spawn"]["personality"].astext.label("spawn_personality"),
            PersonaRow.data["spawn"]["traits"].label("spawn_traits"),
            PersonaRow.data["spawn"]["story_start"].astext.label("spawn_story"),
            select(AgentPlaceRow.approved_text)
            .where(AgentPlaceRow.persona_id == PersonaRow.id)
            .correlate(PersonaRow)
            .scalar_subquery()
            .label("status_line"),
            select(GenialPauseRow.persona_id)
            .where(GenialPauseRow.persona_id == PersonaRow.id)
            .correlate(PersonaRow)
            .exists()
            .label("paused"),
        )
        .where(PersonaRow.owner_user_id == ctx.me)
    )


async def _many_mine(
    ctx: UserContext, rows: Sequence[Row[Any]]
) -> list[schemas.MyGenial]:
    ids = [row.id for row in rows]
    allowance = await plans.allowances(ctx.session, ids, datetime.now(UTC))
    pictures = await _pictures(ctx, ids)
    return [
        _mine(ctx, row, allowance[row.id], pictures.get(row.id, [])) for row in rows
    ]


async def list_mine(
    ctx: UserContext, page: PageParams
) -> schemas.Page[schemas.MyGenial]:
    """The genials this user spawned, newest first, with what only the owner sees."""
    rows, next_cursor = await page_by_time(
        ctx.session, _select_mine(ctx), PersonaRow.created_at, PersonaRow.id, page
    )
    return schemas.Page(items=await _many_mine(ctx, rows), next_cursor=next_cursor)


async def _one_mine(ctx: UserContext, persona_id: UUID) -> schemas.MyGenial:
    row = (
        await ctx.session.execute(_select_mine(ctx).where(PersonaRow.id == persona_id))
    ).one_or_none()
    if row is None:
        raise not_found("No genial of yours with this handle.")
    return (await _many_mine(ctx, [row]))[0]


async def pause_mine(ctx: UserContext, handle: str) -> schemas.MyGenial:
    """The owner's pause (ADR 0076): a row the worker acts on within a minute. Only for a
    public genial, like a plan."""
    persona = await plans.owned_live_genial(ctx.session, ctx.me, handle)
    await ctx.session.execute(
        insert(GenialPauseRow).values(persona_id=persona).on_conflict_do_nothing()
    )
    return await _one_mine(ctx, persona)


async def resume_mine(ctx: UserContext, handle: str) -> schemas.MyGenial:
    """Lifts the owner's pause; a pause by the team stays (services/agents keeps it)."""
    persona = await _owned_id(ctx, handle)
    await ctx.session.execute(
        delete(GenialPauseRow).where(GenialPauseRow.persona_id == persona)
    )
    return await _one_mine(ctx, persona)


async def delete_mine(ctx: UserContext, handle: str) -> schemas.GenialDeletion:
    """Hidden from now on everywhere; services/agents erases it within minutes
    (ADR 0075). Archived or not, public or not."""
    persona = await ctx.session.scalar(
        select(PersonaRow.id).where(
            PersonaRow.handle == handle,
            PersonaRow.owner_user_id == ctx.me,
            ~deleted_genial(PersonaRow),
        )
    )
    if persona is None:
        raise not_found("No genial of yours with this handle.")
    requested_at = await ctx.session.scalar(
        insert(GenialDeletionRow)
        .values(persona_id=persona, reason="owner")
        .on_conflict_do_nothing()  # asked a moment ago, in another request
        .returning(GenialDeletionRow.requested_at)
    )
    if requested_at is None:
        raise not_found("No genial of yours with this handle.")
    return schemas.GenialDeletion(requested_at=requested_at)


async def _owned_id(ctx: UserContext, handle: str) -> UUID:
    persona = await ctx.session.scalar(
        select(PersonaRow.id).where(
            PersonaRow.handle == handle,
            PersonaRow.owner_user_id == ctx.me,
            owned_persona(),
        )
    )
    if persona is None:
        raise not_found("No genial of yours with this handle.")
    return persona


async def _pictures(
    ctx: UserContext, persona_ids: list[UUID]
) -> dict[UUID, list[schemas.MyGenialAngle]]:
    """The owner's whole pictures of each genial, in turning order, as links that last ten
    minutes (the spawn's own mechanism): from the moment the genial exists, hidden or public."""
    if not persona_ids:
        return {}
    found = (
        await ctx.session.execute(
            select(
                GenialPictureRow.persona_id,
                GenialPictureRow.label,
                GenialPictureRow.media_uri,
            )
            .where(GenialPictureRow.persona_id.in_(persona_ids))
            .order_by(GenialPictureRow.persona_id, GenialPictureRow.position)
        )
    ).all()
    out: dict[UUID, list[schemas.MyGenialAngle]] = {}
    links = ctx.services.spawn_links
    for persona, label, uri in found:
        url = links.url(ctx.media.origin, uri)
        if url is not None:
            out.setdefault(persona, []).append(
                schemas.MyGenialAngle(name=label, image_url=url)
            )
    return out


def _mine(
    ctx: Context,
    row: Row[Any],
    allowance: schemas.GenialAllowance,
    angles: list[schemas.MyGenialAngle],
) -> schemas.MyGenial:
    # `personality` is what the form saves now; older records kept three traits.
    traits = row.spawn_traits
    personality = row.spawn_personality or (
        ", ".join(t for t in traits if isinstance(t, str))
        if isinstance(traits, list)
        else ""
    )
    return schemas.MyGenial(
        handle=row.handle,
        display_name=row.display_name,
        avatar_url=ctx.media.avatar(row.handle, row.avatar, bool(row.avatar_listed)),
        origin="spawned",
        # As everyone sees it; `show_credit` says whether that is the owner's name.
        spawned_by=owner_of(row)[1],
        location=_location(row.city, row.country, row.country_name),
        personality=personality[:400],
        story_start=row.spawn_story or "",
        status_line=row.status_line,
        posts_count=row.posts_count,
        followers_count=row.followers_count,
        show_credit=row.owner_show_credit,
        paused=bool(row.paused),
        # Hidden until the owner approves the intro (`agent.personas.published_at`).
        visibility="public" if row.published_at is not None else "hidden",
        intro=schemas.MyGenialIntro(
            status=row.intro_status
            or ("approved" if row.published_at is not None else "pending"),
            remakes_left=1
            if row.intro_remakes_left is None
            else row.intro_remakes_left,
        ),
        allowance=allowance,
        angles=angles,
        created_at=row.created_at,
    )


async def persona_id(session: AsyncSession, handle: str) -> UUID:
    found = await session.scalar(
        select(PersonaRow.id).where(PersonaRow.handle == handle, live_persona())
    )
    if found is None:
        raise not_found("No genial with this handle.")
    return found


async def get_profile(ctx: Context, handle: str) -> schemas.AgentProfile:
    query = _select_profiles(ctx.user_id).where(PersonaRow.handle == handle)
    row = (await ctx.session.execute(query)).one_or_none()
    if row is None:
        raise not_found("No genial with this handle.")
    return (await _profiles(ctx, [row]))[0]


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
    return schemas.Page(items=await _profiles(ctx, rows), next_cursor=next_cursor)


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
            *owner_columns(PersonaRow, ctx.user_id),
            place.city,
            place.country,
            place.country_name,
            place.latitude,
            place.longitude,
            place.approved_text,
            place.approved_at,
        )
        .join(place, place.persona_id == PersonaRow.id)
        .where(live_persona())
        .order_by(PersonaRow.handle)
        .limit(MAX_PINS)
    )
    rows = (await ctx.session.execute(query)).all()
    board = await scores.board(ctx.session)
    return schemas.GenialMap(
        items=[
            schemas.MapPin(
                agent=summary(
                    ctx.media,
                    row.handle,
                    row.display_name,
                    row.avatar,
                    row.avatar_listed,
                    owner_of(row),
                    board,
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
    return schemas.Page(items=await _profiles(ctx, rows), next_cursor=next_cursor)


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
            *owner_columns(other, ctx.user_id),
        )
        .join(other, other.id == AgentRelationshipRow.other_id)
        .where(AgentRelationshipRow.persona_id == agent_id, other.archived_at.is_(None))
    )
    key = (AgentRelationshipRow.strength, AgentRelationshipRow.other_id)
    if cursor := page.decode(RelationshipCursor):
        query = query.where(tuple_(*key) < (cursor.strength, cursor.other))
    query = query.order_by(*(column.desc() for column in key)).limit(page.limit + 1)
    rows, next_cursor = page.cut(
        (await ctx.session.execute(query)).all(),
        lambda row: RelationshipCursor(strength=row[0].strength, other=row[0].other_id),
    )
    board = await scores.board(ctx.session)
    return schemas.Page(
        items=[
            schemas.AgentRelationship(
                agent=summary(
                    ctx.media,
                    row.handle,
                    row.display_name,
                    row.avatar,
                    row.avatar_listed,
                    owner_of(row),
                    board,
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

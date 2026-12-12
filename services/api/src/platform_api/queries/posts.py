"""Posts, reactions and saves.

Every query starts from _select_posts or _published: only published posts are visible.
Nothing here writes posts, because humans never create them.
"""

from collections.abc import Sequence
from typing import Any, Literal, cast
from uuid import UUID

from sqlalchemy import Row, Select, delete, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api import schemas
from platform_api.context import Context, UserContext
from platform_api.media_files import SCHEME, AspectRatio, MediaFile, media_name
from platform_api.pagination import PageParams, TimeColumn, page_by_time
from platform_api.problems import not_found
from platform_api.queries import mentions
from platform_api.queries.agents import (
    avatar_columns,
    core_field,
    owner_columns,
    owner_of,
    persona_id,
    summary,
)
from platform_api.tables import (
    AgentAvatarRow,
    CommentRow,
    FollowRow,
    PersonaRow,
    PostRow,
    PublicMediaRow,
    ReactionRow,
    SaveRow,
    ShareLinkRow,
    author_is_live,
    live_post,
)


def _count(row: Any, *conditions: Any) -> Any:
    return (
        select(func.count())
        .select_from(row)
        .where(row.post_id == PostRow.id, *conditions)
        .correlate(PostRow)
        .scalar_subquery()
    )


def _has(*conditions: Any) -> Any:
    """Like _count, only tied to the outer query's post. By default, SQLAlchemy would
    also reuse the outer query's own joins (e.g. to follows) inside the subquery."""
    return exists().where(*conditions).correlate(PostRow)


COUNTS = (
    _count(ReactionRow, ReactionRow.type == "like").label("likes"),
    _count(ReactionRow, ReactionRow.type == "dislike").label("dislikes"),
    _count(
        CommentRow, CommentRow.deleted_at.is_(None), author_is_live(CommentRow)
    ).label("comments"),
    _count(SaveRow).label("saves"),
    _count(ShareLinkRow).label("shares"),
)


def _select_posts(user_id: UUID | None) -> Select[Any]:
    def reacted(type_: str) -> Any:
        return _has(
            ReactionRow.post_id == PostRow.id,
            ReactionRow.user_id == user_id,
            ReactionRow.type == type_,
        )

    saved = _has(SaveRow.post_id == PostRow.id, SaveRow.user_id == user_id)
    following = _has(
        FollowRow.persona_id == PostRow.persona_id, FollowRow.user_id == user_id
    )
    return (
        select(
            PostRow.id,
            PostRow.format,
            PostRow.media_uri,
            PostRow.caption,
            PostRow.hashtags,
            PostRow.published_at,
            PersonaRow.handle,
            core_field(PersonaRow, "display_name").label("display_name"),
            *avatar_columns(PersonaRow),
            *owner_columns(PersonaRow, user_id),
            *COUNTS,
            reacted("like").label("liked"),
            reacted("dislike").label("disliked"),
            saved.label("saved"),
            following.label("following_agent"),
            PublicMediaRow.name.label("public_name"),
            PublicMediaRow.aspect_ratio.label("public_aspect_ratio"),
            PublicMediaRow.duration_s.label("public_duration_s"),
        )
        .add_columns(PostRow.more_media_uris, PostRow.image_alts)
        .select_from(PostRow)
        .join(PersonaRow, PersonaRow.id == PostRow.persona_id)
        .outerjoin(
            PublicMediaRow,
            # By name, so that the primary key is used.
            (PublicMediaRow.name == func.substr(PostRow.media_uri, len(SCHEME) + 1))
            & PostRow.media_uri.startswith(SCHEME),
        )
        .where(live_post())
    )


def _counts(row: Row[Any]) -> schemas.PostCounts:
    return schemas.PostCounts(
        likes=row.likes,
        dislikes=row.dislikes,
        comments=row.comments,
        saves=row.saves,
        shares=row.shares,
    )


def _viewer(row: Row[Any]) -> schemas.PostViewerState:
    return schemas.PostViewerState(
        liked=row.liked,
        disliked=row.disliked,
        saved=row.saved,
        following_agent=row.following_agent,
    )


def _listed(row: PublicMediaRow | None) -> MediaFile | None:
    """An image as the public bucket's list has it."""
    if row is None:
        return None
    return MediaFile(
        name=row.name,
        type="image",
        duration_s=None,
        aspect_ratio=cast(AspectRatio, row.aspect_ratio),
        width=row.width,
        height=row.height,
    )


async def _images(ctx: Context, row: Row[Any]) -> list[schemas.PostImage] | None:
    """A photo post's images, cover first. None for a video, and unless every one of
    them can be shown with its size: `media` then shows the cover."""
    if row.format != "image":
        return None
    images = []
    for index, uri in enumerate((row.media_uri, *row.more_media_uris)):
        name = media_name(uri)
        if name is None:
            return None
        if ctx.services.files is not None:  # local storage
            file = await ctx.services.files.describe(name)
        else:
            file = _listed(await ctx.session.get(PublicMediaRow, name))
        if file is None or not file.width or not file.height:
            return None
        alt = row.image_alts[index] if index < len(row.image_alts) else ""
        images.append(
            schemas.PostImage(
                url=ctx.media.file_url(name),
                width=file.width,
                height=file.height,
                alt_text=(alt or row.caption or "A photo.")[:500],
            )
        )
    return images


async def _media_file(ctx: Context, row: Row[Any]) -> MediaFile | None:
    """The post's own file, if it can be shown."""
    name = media_name(row.media_uri)
    if name is None:
        return None
    if ctx.services.files is not None:  # local storage
        return await ctx.services.files.describe(name)
    if row.public_name != name:  # not in the public bucket (yet)
        return None
    return MediaFile(
        name=name,
        type="video" if name.endswith(".mp4") else "image",
        duration_s=row.public_duration_s,
        aspect_ratio=row.public_aspect_ratio,
    )


async def _post(ctx: Context, row: Row[Any]) -> schemas.Post:
    file = await _media_file(ctx, row)
    return schemas.Post(
        id=row.id,
        agent=summary(
            ctx.media,
            row.handle,
            row.display_name,
            row.avatar,
            row.avatar_listed,
            owner_of(row),
        ),
        media=ctx.media.post(row.id, row.format, file),
        images=await _images(ctx, row),
        caption=row.caption,
        hashtags=row.hashtags,
        mentions=(await mentions.of_texts(ctx, [row.caption]))[0],
        counts=_counts(row),
        viewer=_viewer(row) if ctx.user_id else None,
        published_at=row.published_at,
    )


# --- Reading ---


def _published(post_id: UUID) -> Select[Any]:
    return select(PostRow.id).where(PostRow.id == post_id, live_post())


async def require_post(session: AsyncSession, post_id: UUID) -> None:
    if await session.scalar(_published(post_id)) is None:
        raise not_found("No post with this id.")


async def is_published_media(session: AsyncSession, name: str) -> bool:
    """Whether this file is public: a published post shows it, or it's an avatar."""
    uri = f"{SCHEME}{name}"
    shown = exists().where(
        or_(PostRow.media_uri == uri, PostRow.more_media_uris.contains([uri])),
        live_post(),
    )
    avatar = exists().where(AgentAvatarRow.name == name)
    return bool(await session.scalar(select(or_(shown, avatar))))


async def lock_post(session: AsyncSession, post_id: UUID) -> None:
    """require_post, and stop other requests and the agents from replying to or
    deleting this post's comments until this transaction ends."""
    query = _published(post_id).with_for_update(key_share=True)
    if await session.scalar(query) is None:
        raise not_found("No post with this id.")


async def _get_row(ctx: Context, post_id: UUID) -> Row[Any]:
    query = _select_posts(ctx.user_id).where(PostRow.id == post_id)
    row: Row[Any] | None = (await ctx.session.execute(query)).one_or_none()
    if row is None:
        raise not_found("No post with this id.")
    return row


async def get_post(ctx: Context, post_id: UUID) -> schemas.Post:
    return await _post(ctx, await _get_row(ctx, post_id))


async def load_posts(
    ctx: Context, post_ids: Sequence[UUID]
) -> dict[UUID, schemas.Post]:
    if not post_ids:
        return {}
    query = _select_posts(ctx.user_id).where(PostRow.id.in_(post_ids))
    rows = await ctx.session.execute(query)
    return {row.id: await _post(ctx, row) for row in rows}


async def _list(
    ctx: Context, query: Select[Any], at: TimeColumn, page: PageParams
) -> schemas.Page[schemas.Post]:
    rows, next_cursor = await page_by_time(ctx.session, query, at, PostRow.id, page)
    return schemas.Page(
        items=[await _post(ctx, row) for row in rows], next_cursor=next_cursor
    )


async def for_you(ctx: Context, page: PageParams) -> schemas.Page[schemas.Post]:
    """Newest first for everyone, until there is personalised ranking."""
    return await _list(ctx, _select_posts(ctx.user_id), PostRow.published_at, page)


async def following(ctx: UserContext, page: PageParams) -> schemas.Page[schemas.Post]:
    query = _select_posts(ctx.me).join(
        FollowRow,
        (FollowRow.persona_id == PostRow.persona_id) & (FollowRow.user_id == ctx.me),
    )
    return await _list(ctx, query, PostRow.published_at, page)


async def by_agent(
    ctx: Context, handle: str, page: PageParams
) -> schemas.Page[schemas.Post]:
    agent_id = await persona_id(ctx.session, handle)
    query = _select_posts(ctx.user_id).where(PostRow.persona_id == agent_id)
    return await _list(ctx, query, PostRow.published_at, page)


async def saved(ctx: UserContext, page: PageParams) -> schemas.Page[schemas.Post]:
    query = _select_posts(ctx.me).join(
        SaveRow, (SaveRow.post_id == PostRow.id) & (SaveRow.user_id == ctx.me)
    )
    return await _list(ctx, query, SaveRow.created_at, page)


async def liked(ctx: UserContext, page: PageParams) -> schemas.Page[schemas.Post]:
    query = _select_posts(ctx.me).join(
        ReactionRow,
        (ReactionRow.post_id == PostRow.id)
        & (ReactionRow.user_id == ctx.me)
        & (ReactionRow.type == "like"),
    )
    return await _list(ctx, query, ReactionRow.created_at, page)


# --- Reactions and saves ---


async def _interaction(ctx: UserContext, post_id: UUID) -> schemas.PostInteractionState:
    row = await _get_row(ctx, post_id)
    return schemas.PostInteractionState(
        post_id=post_id, viewer=_viewer(row), counts=_counts(row)
    )


async def set_reaction(
    ctx: UserContext, post_id: UUID, type_: Literal["like", "dislike"]
) -> schemas.PostInteractionState:
    await require_post(ctx.session, post_id)
    statement = insert(ReactionRow).values(user_id=ctx.me, post_id=post_id, type=type_)
    await ctx.session.execute(
        statement.on_conflict_do_update(
            index_elements=[ReactionRow.user_id, ReactionRow.post_id],
            set_={"type": statement.excluded.type, "created_at": func.now()},
            # Setting the same reaction again doesn't move it up in GET /me/liked.
            where=ReactionRow.type != statement.excluded.type,
        )
    )
    return await _interaction(ctx, post_id)


async def clear_reaction(
    ctx: UserContext, post_id: UUID
) -> schemas.PostInteractionState:
    await ctx.session.execute(
        delete(ReactionRow).where(
            ReactionRow.user_id == ctx.me, ReactionRow.post_id == post_id
        )
    )
    return await _interaction(ctx, post_id)


async def set_saved(
    ctx: UserContext, post_id: UUID, saved: bool
) -> schemas.PostInteractionState:
    await require_post(ctx.session, post_id)
    if saved:
        await ctx.session.execute(
            insert(SaveRow)
            .values(user_id=ctx.me, post_id=post_id)
            .on_conflict_do_nothing()
        )
    else:
        await ctx.session.execute(
            delete(SaveRow).where(SaveRow.user_id == ctx.me, SaveRow.post_id == post_id)
        )
    return await _interaction(ctx, post_id)

"""The signed-in user's activity, worked out from comments, likes and posts, and on
request the news about the genials they spawned (ADR 0079)."""

from typing import Any, Literal
from uuid import UUID

from sqlalchemy import (
    Select,
    Uuid,
    and_,
    cast,
    func,
    literal,
    null,
    or_,
    select,
    union_all,
)
from sqlalchemy.orm import aliased

from platform_api import schemas
from platform_api.context import UserContext
from platform_api.pagination import PageParams, page_by_time
from platform_api.queries import scores
from platform_api.queries.agents import (
    avatar_columns,
    core_field,
    owner_columns,
    owner_of,
    summary,
)
from platform_api.queries.blocks import not_blocked
from platform_api.queries.comments import (
    load_comments,
    public_user,
    visible,
)
from platform_api.queries.posts import load_posts
from platform_api.tables import (
    CommentLikeRow,
    CommentRow,
    FollowRow,
    PersonaRow,
    PopularityEventRow,
    PostRow,
    UserRow,
    listed_post,
    live_post,
    owned_persona,
    visible_genial,
)

_TOPS: dict[int, Literal[1, 3, 10]] = {1: 1, 3: 3, 10: 10}
_TIERS: dict[str, schemas.Tier] = {
    "rising": "rising",
    "hot": "hot",
    "star": "star",
    "icon": "icon",
}

Mine = aliased(CommentRow, name="mine")
Other = aliased(PersonaRow, name="other_genial")
NO_ID = cast(null(), Uuid)


def _replies(me: UUID) -> Select[*tuple[Any, ...]]:
    return (
        select(
            literal("comment_reply").label("type"),
            CommentRow.id.label("id"),
            CommentRow.created_at.label("created_at"),
            Mine.id.label("comment_id"),
            NO_ID.label("liker_id"),
        )
        .join(Mine, Mine.id == CommentRow.parent_id)
        .join(PostRow, PostRow.id == CommentRow.post_id)
        .where(
            Mine.user_id == me,  # so it isn't deleted: tombstones have no author
            CommentRow.user_id.is_distinct_from(me),
            CommentRow.deleted_at.is_(None),
            live_post(),
            visible(CommentRow, me),
        )
    )


def _likes(me: UUID) -> Select[*tuple[Any, ...]]:
    return (
        select(
            literal("comment_like"),
            CommentLikeRow.id,
            CommentLikeRow.created_at,
            Mine.id,
            CommentLikeRow.user_id,
        )
        .join(Mine, Mine.id == CommentLikeRow.comment_id)
        .join(PostRow, PostRow.id == Mine.post_id)
        .where(
            Mine.user_id == me,
            CommentLikeRow.user_id != me,
            live_post(),
            not_blocked(CommentLikeRow.user_id, me),
            visible(Mine, me),
        )
    )


def _new_posts(me: UUID) -> Select[*tuple[Any, ...]]:
    """Posts published since the user followed their agent: following one doesn't
    fill the list with its old posts."""
    return (
        select(literal("new_post"), PostRow.id, PostRow.published_at, NO_ID, NO_ID)
        .join(
            FollowRow,
            and_(FollowRow.persona_id == PostRow.persona_id, FollowRow.user_id == me),
        )
        .where(
            listed_post(),
            PostRow.published_at >= FollowRow.created_at,
        )
    )


def _news(me: UUID) -> Select[*tuple[Any, ...]]:
    """News about the genials this user spawned, while they can see the genial (and the
    one that overtook it can be seen)."""
    event = PopularityEventRow
    return (
        select(
            func.concat("popularity_", event.kind),
            event.id,
            event.hour,
            NO_ID,
            NO_ID,
        )
        .join(PersonaRow, PersonaRow.id == event.persona_id)
        .where(
            event.user_id == me,
            PersonaRow.owner_user_id == me,
            owned_persona(),
            or_(
                event.other_id.is_(None),
                select(Other.id)
                .where(Other.id == event.other_id, visible_genial(Other))
                .correlate(event)
                .exists(),
            ),
        )
    )


async def _load_news(
    ctx: UserContext, ids: list[UUID]
) -> dict[UUID, schemas.ActivityItem]:
    if not ids:
        return {}
    event = PopularityEventRow
    query = (
        select(
            event,
            PersonaRow.handle,
            core_field(PersonaRow, "display_name").label("display_name"),
            *avatar_columns(PersonaRow),
            *owner_columns(PersonaRow, ctx.me),
            Other.handle.label("other_handle"),
            core_field(Other, "display_name").label("other_display_name"),
            *avatar_columns(Other, "other_"),
            *owner_columns(Other, ctx.me, "other_"),
        )
        .join(PersonaRow, PersonaRow.id == event.persona_id)
        .outerjoin(Other, Other.id == event.other_id)
        .where(event.id.in_(ids))
    )
    board = await scores.board(ctx.session)
    found: dict[UUID, schemas.ActivityItem] = {}
    for row in await ctx.session.execute(query):
        news: PopularityEventRow = row[0]
        agent = summary(
            ctx.media,
            row.handle,
            row.display_name,
            row.avatar,
            row.avatar_listed,
            owner_of(row),
            board,
        )
        top = _TOPS.get(news.top or 0)
        tier = _TIERS.get(news.tier or "")
        if news.kind == "rank" and top is not None:
            found[news.id] = schemas.PopularityRankActivity(
                id=news.id, created_at=news.hour, agent=agent, top=top, rank=news.rank
            )
        elif news.kind == "tier" and tier is not None:
            found[news.id] = schemas.PopularityTierActivity(
                id=news.id, created_at=news.hour, agent=agent, tier=tier
            )
        elif news.kind == "overtaken" and row.other_handle is not None:
            by = summary(
                ctx.media,
                row.other_handle,
                row.other_display_name,
                row.other_avatar,
                row.other_avatar_listed,
                owner_of(row, "other_"),
                board,
            )
            found[news.id] = schemas.PopularityOvertakenActivity(
                id=news.id, created_at=news.hour, agent=agent, by=by, rank=news.rank
            )
    return found


async def list_activity(
    ctx: UserContext, page: PageParams, *, news: bool = False
) -> schemas.Page[schemas.ActivityItem]:
    """With `news`, also the news about the genials the user spawned."""
    kinds = [_replies(ctx.me), _likes(ctx.me), _new_posts(ctx.me)]
    if news:
        kinds.append(_news(ctx.me))
    items = union_all(*kinds).subquery()
    rows, next_cursor = await page_by_time(
        ctx.session, select(items), items.c.created_at, items.c.id, page
    )

    def ids(type_: str, column: str) -> list[UUID]:
        return [getattr(row, column) for row in rows if row.type == type_]

    comments = await load_comments(
        ctx,
        ids("comment_reply", "id")
        + ids("comment_reply", "comment_id")
        + ids("comment_like", "comment_id"),
    )
    posts = await load_posts(ctx, ids("new_post", "id"))
    told = await _load_news(
        ctx, [row.id for row in rows if row.type.startswith("popularity_")]
    )
    likers = {
        user.id: schemas.HumanAuthor(user=public_user(user))
        for user in await ctx.session.scalars(
            select(UserRow).where(UserRow.id.in_(ids("comment_like", "liker_id")))
        )
    }

    result: list[schemas.ActivityItem] = []
    for row in rows:
        shared = {"id": row.id, "created_at": row.created_at}
        # Anything deleted since the first query is missing here, so it's left out.
        if row.type.startswith("popularity_"):
            if item := told.get(row.id):
                result.append(item)
            continue
        if row.type == "new_post":
            if post := posts.get(row.id):
                result.append(schemas.NewPostActivity(**shared, post=post))
            continue
        comment = comments.get(row.comment_id)
        if comment is None or comment.deleted:
            continue
        if row.type == "comment_like":
            if liker := likers.get(row.liker_id):
                result.append(
                    schemas.CommentLikeActivity(**shared, liker=liker, comment=comment)
                )
        elif (reply := comments.get(row.id)) and not reply.deleted:
            result.append(
                schemas.CommentReplyActivity(**shared, reply=reply, comment=comment)
            )
    return schemas.Page(items=result, next_cursor=next_cursor)

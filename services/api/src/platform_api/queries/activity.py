"""The signed-in user's activity, worked out from comments, likes and posts."""

from typing import Any
from uuid import UUID

from sqlalchemy import Select, Uuid, and_, cast, literal, null, select, union_all
from sqlalchemy.orm import aliased

from platform_api import schemas
from platform_api.context import UserContext
from platform_api.pagination import PageParams, page_by_time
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
    PostRow,
    UserRow,
)

Mine = aliased(CommentRow, name="mine")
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
            PostRow.status == "published",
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
            PostRow.status == "published",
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
            PostRow.status == "published",
            PostRow.published_at >= FollowRow.created_at,
        )
    )


async def list_activity(
    ctx: UserContext, page: PageParams
) -> schemas.Page[schemas.ActivityItem]:
    items = union_all(_replies(ctx.me), _likes(ctx.me), _new_posts(ctx.me)).subquery()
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

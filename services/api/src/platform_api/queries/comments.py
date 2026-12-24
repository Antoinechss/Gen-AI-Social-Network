"""Comments, replies and comment likes."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import Annotated, Any
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field
from sqlalchemy import (
    ColumnElement,
    Row,
    Select,
    and_,
    delete,
    exists,
    func,
    or_,
    select,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from platform_api import schemas
from platform_api.context import Context, UserContext
from platform_api.moderation.service import Prejudged, record, screen_comment
from platform_api.pagination import Cursor, PageParams, TimeCursor, page_by_time
from platform_api.problems import Problem, not_found, validation_failed
from platform_api.queries import mentions, scores
from platform_api.queries.agents import (
    avatar_columns,
    core_field,
    owner_columns,
    owner_of,
    summary,
)
from platform_api.queries.blocks import not_blocked
from platform_api.queries.posts import lock_post, require_post
from platform_api.restrictions import refuse_muted
from platform_api.tables import (
    CommentLikeRow,
    CommentRow,
    PersonaRow,
    PostRow,
    UserRow,
    author_is_live,
    live_post,
)

PREVIEW_REPLIES = 3

Parent = aliased(CommentRow, name="parent")
ParentUser = aliased(UserRow, name="parent_user")
ParentPersona = aliased(PersonaRow, name="parent_persona")


# --- Visibility ---


def visible(comment: Any, viewer_id: UUID | None) -> ColumnElement[bool]:
    """Whether the viewer can see a comment (CommentRow or an alias): neither its author
    nor its thread's is blocked. Tombstones are visible."""
    # A comment of an archived genial is hidden from everyone (ADR 0035).
    if viewer_id is None:
        return author_is_live(comment)
    root = aliased(CommentRow)
    blocked_thread = (
        exists()
        .where(root.id == comment.root_id, ~not_blocked(root.user_id, viewer_id))
        .correlate(comment)
    )
    return and_(
        author_is_live(comment),
        not_blocked(comment.user_id, viewer_id),
        ~blocked_thread,
    )


# --- Reading ---


def _select_comments(viewer_id: UUID | None) -> Select[Any]:
    """Comments on published posts that the viewer can see."""
    reply = aliased(CommentRow)
    reply_count = (
        select(func.count())
        .select_from(reply)
        .where(
            reply.root_id == CommentRow.id,
            not_blocked(reply.user_id, viewer_id),
            author_is_live(reply),
        )
        .correlate(CommentRow)
        .scalar_subquery()
    )
    liked = (
        exists()
        .where(
            CommentLikeRow.comment_id == CommentRow.id,
            CommentLikeRow.user_id == viewer_id,
        )
        .correlate(CommentRow)
    )
    return (
        select(
            CommentRow,
            UserRow,
            core_field(PersonaRow, "display_name").label("agent_name"),
            Parent,
            ParentUser,
            core_field(ParentPersona, "display_name").label("parent_agent_name"),
            and_(not_blocked(Parent.user_id, viewer_id), author_is_live(Parent)).label(
                "parent_visible"
            ),
            reply_count.label("reply_count"),
            liked.label("liked"),
            *avatar_columns(PersonaRow),
            *avatar_columns(ParentPersona, "parent_"),
            *owner_columns(PersonaRow, viewer_id),
            *owner_columns(ParentPersona, viewer_id, "parent_"),
        )
        .select_from(CommentRow)
        .join(PostRow, PostRow.id == CommentRow.post_id)
        .outerjoin(UserRow, UserRow.id == CommentRow.user_id)
        .outerjoin(
            PersonaRow,
            and_(
                CommentRow.author_is_agent,
                PersonaRow.handle == CommentRow.author_handle,
            ),
        )
        .outerjoin(Parent, Parent.id == CommentRow.parent_id)
        .outerjoin(ParentUser, ParentUser.id == Parent.user_id)
        .outerjoin(
            ParentPersona,
            and_(Parent.author_is_agent, ParentPersona.handle == Parent.author_handle),
        )
        .where(
            live_post(),
            visible(CommentRow, viewer_id),
        )
    )


def public_user(user: UserRow) -> schemas.PublicUser:
    return schemas.PublicUser(
        id=user.id, username=user.username, created_at=user.created_at
    )


def _gone(ctx: Context, comment: CommentRow) -> bool:
    """A tombstone for this viewer: deleted, or hidden by reports (its author still sees
    it as it is)."""
    if comment.deleted_at is not None:
        return True
    return comment.hidden_at is not None and comment.user_id != ctx.user_id


def _author(
    ctx: Context,
    comment: CommentRow | None,
    user: UserRow | None,
    agent_name: str | None,
    avatar: str | None,
    listed: bool | None,
    owner: tuple[bool, schemas.PublicUser | None],
    board: scores.Board,
) -> schemas.HumanAuthor | schemas.AgentAuthor | None:
    if comment is None or _gone(ctx, comment):
        return None
    if user is not None:
        return schemas.HumanAuthor(user=public_user(user))
    handle = comment.author_handle
    name = agent_name or handle
    return schemas.AgentAuthor(
        agent=summary(ctx.media, handle, name, avatar, listed, owner, board)
    )


def _comment(ctx: Context, row: Row[Any], board: scores.Board) -> schemas.Comment:
    values: tuple[Any, ...] = row[:6]
    comment, user, agent_name, parent, parent_user, parent_agent_name = values
    deleted = _gone(ctx, comment)
    return schemas.Comment(
        id=comment.id,
        post_id=comment.post_id,
        root_id=comment.root_id or comment.id,
        parent_id=comment.parent_id,
        reply_to=(
            _author(
                ctx,
                parent,
                parent_user,
                parent_agent_name,
                row.parent_avatar,
                row.parent_avatar_listed,
                owner_of(row, "parent_"),
                board,
            )
            if row.parent_visible
            else None
        ),
        author=_author(
            ctx,
            comment,
            user,
            agent_name,
            row.avatar,
            row.avatar_listed,
            owner_of(row),
            board,
        ),
        text=None if deleted else comment.text,
        deleted=deleted,
        reply_count=row.reply_count,
        likes=0 if deleted else comment.likes,
        viewer=schemas.CommentViewerState(liked=row.liked) if ctx.user_id else None,
        created_at=comment.created_at,
    )


async def _comments(ctx: Context, rows: Iterable[Row[Any]]) -> list[schemas.Comment]:
    """The rows as comments, with the agents their texts mention."""
    board = await scores.board(ctx.session)
    comments = [_comment(ctx, row, board) for row in rows]
    return await mentions.add_to(ctx, comments, [c.text for c in comments])


async def load_comments(
    ctx: Context, comment_ids: Iterable[UUID]
) -> dict[UUID, schemas.Comment]:
    """Those of these comments the viewer can see."""
    ids = set(comment_ids)
    if not ids:
        return {}
    query = _select_comments(ctx.user_id).where(CommentRow.id.in_(ids))
    # Rows may already be in the session, from before an UPDATE in this request.
    rows = await ctx.session.execute(
        query, execution_options={"populate_existing": True}
    )
    listed = list(rows)
    comments = await _comments(ctx, listed)
    return {row[0].id: comment for row, comment in zip(listed, comments, strict=True)}


class ThreadCursor(Cursor):
    likes: Annotated[int, Field(ge=0, le=2**31 - 1)]
    at: AwareDatetime
    id: UUID


async def list_threads(
    ctx: Context, post_id: UUID, page: PageParams
) -> schemas.Page[schemas.CommentThread]:
    """Most liked first, then newest."""
    await require_post(ctx.session, post_id)
    key = (CommentRow.likes, CommentRow.created_at, CommentRow.id)
    query = _select_comments(ctx.user_id).where(
        CommentRow.post_id == post_id, CommentRow.root_id.is_(None)
    )
    if cursor := page.decode(ThreadCursor):
        query = query.where(tuple_(*key) < (cursor.likes, cursor.at, cursor.id))
    query = query.order_by(*(column.desc() for column in key)).limit(page.limit + 1)
    rows, next_cursor = page.cut(
        (await ctx.session.execute(query)).all(),
        lambda row: ThreadCursor(
            likes=row[0].likes, at=row[0].created_at, id=row[0].id
        ),
    )
    comments = await _comments(ctx, rows)
    previews = await _first_replies(ctx, [comment.id for comment in comments])
    return schemas.Page(
        items=[_thread(comment, previews[comment.id]) for comment in comments],
        next_cursor=next_cursor,
    )


async def _first_replies(
    ctx: Context, root_ids: Sequence[UUID]
) -> defaultdict[UUID, list[schemas.Comment]]:
    """Each thread's oldest replies: one more than is shown, to know if there are
    others."""
    replies: defaultdict[UUID, list[schemas.Comment]] = defaultdict(list)
    if not root_ids:
        return replies
    position = func.row_number().over(
        partition_by=CommentRow.root_id, order_by=(CommentRow.created_at, CommentRow.id)
    )
    ranked = (
        select(CommentRow.id, position.label("position"))
        .where(
            CommentRow.root_id.in_(root_ids),
            not_blocked(CommentRow.user_id, ctx.user_id),
        )
        .subquery()
    )
    first = select(ranked.c.id).where(ranked.c.position <= PREVIEW_REPLIES + 1)
    query = (
        _select_comments(ctx.user_id)
        .where(CommentRow.id.in_(first))
        .order_by(CommentRow.created_at, CommentRow.id)
    )
    found = (await ctx.session.execute(query)).all()
    for row, comment in zip(found, await _comments(ctx, found), strict=True):
        replies[row[0].root_id].append(comment)
    return replies


def _thread(
    comment: schemas.Comment, first: list[schemas.Comment]
) -> schemas.CommentThread:
    shown = first[:PREVIEW_REPLIES]
    more = len(first) > PREVIEW_REPLIES
    return schemas.CommentThread(
        **dict(comment),
        replies=shown,
        # The cursor GET /comments/{comment_id}/replies uses after these replies.
        replies_next_cursor=(
            TimeCursor(at=shown[-1].created_at, id=shown[-1].id).encode()
            if more
            else None
        ),
    )


async def list_replies(
    ctx: Context, comment_id: UUID, page: PageParams
) -> schemas.Page[schemas.Comment]:
    comment = (await load_comments(ctx, [comment_id])).get(comment_id)
    if comment is None:
        raise not_found("No comment with this id.")
    query = _select_comments(ctx.user_id).where(CommentRow.root_id == comment.root_id)
    rows, next_cursor = await page_by_time(
        ctx.session,
        query,
        CommentRow.created_at,
        CommentRow.id,
        page,
        oldest_first=True,
    )
    return schemas.Page(items=await _comments(ctx, rows), next_cursor=next_cursor)


# --- Writing ---


async def create_comment(
    ctx: UserContext,
    post_id: UUID,
    request: schemas.CreateCommentRequest,
    prejudged: Prejudged,
) -> schemas.Comment:
    # Again, now the account is locked: a mute may have started while it was judged.
    await refuse_muted(ctx.session, ctx.me)
    judgement = await screen_comment(
        ctx.session, ctx.services.moderator, ctx.me, request.text, prejudged
    )
    root_id = None
    if request.parent_id is None:
        await require_post(ctx.session, post_id)
    else:
        await lock_post(ctx.session, post_id)
        root_id = await _root_to_reply_in(ctx, post_id, request.parent_id)
    username = await ctx.session.scalar(
        select(UserRow.username).where(UserRow.id == ctx.me)
    )
    comment_id = uuid4()
    await ctx.session.execute(
        insert(CommentRow).values(
            id=comment_id,
            post_id=post_id,
            parent_id=request.parent_id,
            root_id=root_id,
            user_id=ctx.me,
            author_handle=username,
            author_is_agent=False,
            text=request.text,
            likes=0,
        )
    )
    comment = (await load_comments(ctx, [comment_id])).get(comment_id)
    if comment is None:  # a block just hid the thread: as if it had come first
        raise _cannot_reply()
    await record(ctx.session, "comment", comment_id, ctx.me, judgement)
    return comment


def _cannot_reply() -> Problem:
    """The same answer for every reason, so blocks aren't revealed."""
    return validation_failed(("/parent_id", "You can't reply to this comment."))


async def _root_to_reply_in(ctx: UserContext, post_id: UUID, parent_id: UUID) -> UUID:
    root_id = await ctx.session.scalar(
        select(func.coalesce(CommentRow.root_id, CommentRow.id)).where(
            CommentRow.id == parent_id,
            CommentRow.post_id == post_id,
            CommentRow.deleted_at.is_(None),
            # Hidden by reports counts as deleted, except for its author.
            or_(CommentRow.hidden_at.is_(None), CommentRow.user_id == ctx.me),
            visible(CommentRow, ctx.me),
        )
    )
    if root_id is None:
        raise _cannot_reply()
    return root_id


async def delete_comment(ctx: UserContext, comment_id: UUID) -> None:
    missing = not_found("No comment with this id.")
    post_id = await ctx.session.scalar(
        select(CommentRow.post_id).where(CommentRow.id == comment_id)
    )
    if post_id is None:
        raise missing
    await lock_post(ctx.session, post_id)
    # Read after locking, so this sees any deletion that just happened.
    row = (
        await ctx.session.execute(
            select(
                CommentRow.user_id, visible(CommentRow, ctx.me).label("visible")
            ).where(CommentRow.id == comment_id, CommentRow.deleted_at.is_(None))
        )
    ).one_or_none()
    if row is None:
        raise missing
    if row.user_id != ctx.me:
        if not row.visible:
            raise missing
        raise Problem(
            403,
            "not_owner",
            "Not the author",
            "Only the author can delete this comment.",
        )
    await erase_comments(ctx.session, [comment_id])


async def erase_comments(session: AsyncSession, comment_ids: Sequence[UUID]) -> None:
    """Delete comments, keeping those with replies as tombstones. Also removes earlier
    tombstones left without replies. Their posts must be locked (lock_post)."""
    if not comment_ids:
        return
    root = func.coalesce(CommentRow.root_id, CommentRow.id)
    threads = list(
        await session.scalars(
            select(root).where(CommentRow.id.in_(comment_ids)).distinct()
        )
    )
    await session.execute(
        delete(CommentLikeRow).where(CommentLikeRow.comment_id.in_(comment_ids))
    )
    await session.execute(
        update(CommentRow)
        .where(CommentRow.id.in_(comment_ids))
        .values(deleted_at=func.now(), user_id=None, author_handle="", text="", likes=0)
        .execution_options(synchronize_session=False)
    )
    reply = aliased(CommentRow)
    prune = (
        delete(CommentRow)
        .where(
            root.in_(threads),
            CommentRow.deleted_at.is_not(None),
            ~exists().where(reply.parent_id == CommentRow.id),
        )
        .returning(CommentRow.id)
        .execution_options(synchronize_session=False)
    )
    while (await session.scalars(prune)).all():
        pass  # each pass can leave the parents without replies


# --- Likes ---


async def set_liked(
    ctx: UserContext, comment_id: UUID, liked: bool
) -> schemas.CommentLikeState:
    # Locked so it can't be deleted meanwhile, and its counter matches its likes.
    target = (
        select(CommentRow.id)
        .join(PostRow, PostRow.id == CommentRow.post_id)
        .where(
            CommentRow.id == comment_id,
            CommentRow.deleted_at.is_(None),
            # A comment hidden by reports can't be liked, except by its author.
            or_(CommentRow.hidden_at.is_(None), CommentRow.user_id == ctx.me),
            live_post(),
            visible(CommentRow, ctx.me),
        )
        .with_for_update(key_share=True, of=CommentRow)
    )
    if await ctx.session.scalar(target) is None:
        raise not_found("No comment with this id.")
    if liked:
        changed = await ctx.session.scalar(
            insert(CommentLikeRow)
            .values(id=uuid4(), comment_id=comment_id, user_id=ctx.me)
            .on_conflict_do_nothing()
            .returning(CommentLikeRow.id)
        )
    else:
        changed = await ctx.session.scalar(
            delete(CommentLikeRow)
            .where(
                CommentLikeRow.comment_id == comment_id,
                CommentLikeRow.user_id == ctx.me,
            )
            .returning(CommentLikeRow.id)
        )
    step = 0 if changed is None else (1 if liked else -1)
    likes = await ctx.session.scalar(
        update(CommentRow)
        .where(CommentRow.id == comment_id)
        .values(likes=CommentRow.likes + step)
        .returning(CommentRow.likes)
        .execution_options(synchronize_session=False)
    )
    return schemas.CommentLikeState(
        comment_id=comment_id, liked=liked, likes=likes or 0
    )

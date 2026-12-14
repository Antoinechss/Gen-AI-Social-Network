"""Share links, view events, reports and blocks."""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, distinct, func, select, update
from sqlalchemy.dialects.postgresql import insert

from platform_api import schemas
from platform_api.context import Context, UserContext
from platform_api.pagination import PageParams, page_by_time
from platform_api.problems import (
    Problem,
    not_found,
    sharing_disabled,
    validation_failed,
)
from platform_api.queries.agents import persona_id
from platform_api.queries.comments import public_user
from platform_api.queries.posts import require_post
from platform_api.tables import (
    BlockRow,
    CommentRow,
    EventRow,
    PostRow,
    ReportRow,
    ShareLinkRow,
    UserRow,
    ViewRow,
    live_post,
)

# --- Shares ---


async def _create_link(
    ctx: Context, request: schemas.ShareRequest | None, **target: UUID
) -> ShareLinkRow:
    link = ShareLinkRow(
        slug=secrets.token_urlsafe(8),
        user_id=ctx.user_id,
        device_id=ctx.device_id,
        channel=request.channel if request else None,
        **target,
    )
    ctx.session.add(link)
    await ctx.session.flush()
    await ctx.session.refresh(link, ["created_at"])
    return link


def _refuse_unless_sharing(ctx: Context) -> None:
    """No share links while the server has no public address for them (API_SHARING_ENABLED)."""
    if not ctx.services.settings.sharing_enabled:
        raise sharing_disabled()


async def share_post(
    ctx: Context, post_id: UUID, request: schemas.ShareRequest | None
) -> schemas.ShareLink:
    _refuse_unless_sharing(ctx)
    await require_post(ctx.session, post_id)
    link = await _create_link(ctx, request, post_id=post_id)
    base = ctx.services.settings.share_base_url.rstrip("/")
    return schemas.ShareLink(
        post_id=post_id, url=f"{base}/p/{link.slug}", created_at=link.created_at
    )


async def share_agent(
    ctx: Context, handle: str, request: schemas.ShareRequest | None
) -> schemas.AgentShareLink:
    _refuse_unless_sharing(ctx)
    agent_id = await persona_id(ctx.session, handle)
    link = await _create_link(ctx, request, persona_id=agent_id)
    base = ctx.services.settings.share_base_url.rstrip("/")
    return schemas.AgentShareLink(
        handle=handle, url=f"{base}/a/{handle}", created_at=link.created_at
    )


# --- Views ---


async def record_views(ctx: Context, batch: schemas.ViewBatch) -> None:
    """Skips events already recorded, and those for posts that aren't published."""
    published = set(
        await ctx.session.scalars(
            select(PostRow.id).where(
                PostRow.id.in_({event.post_id for event in batch.events}),
                live_post(),
            )
        )
    )
    values = [
        event.model_dump() | {"user_id": ctx.user_id, "device_id": ctx.device_id}
        # Always in the same order: batches sent twice at once can't deadlock.
        for event in sorted(batch.events, key=lambda event: event.view_id)
        if event.post_id in published
    ]
    if not values:
        return
    added = set(
        await ctx.session.scalars(
            insert(ViewRow)
            .values(values)
            .on_conflict_do_nothing()
            .returning(ViewRow.view_id)
        )
    )
    # Each new view is also an event (our analytics): once, as the view is.
    now = datetime.now(UTC)
    await _add_events(
        ctx,
        [
            {
                "event_id": value["view_id"],
                "kind": "post_view",
                "post_id": value["post_id"],
                "watch_time_ms": value["watch_time_ms"],
                "completed": value["completion"] >= COMPLETED,
                "occurred_at": now,
            }
            for value in values
            if value["view_id"] in added
        ],
    )


async def record_app_events(ctx: Context, batch: schemas.AppEventBatch) -> None:
    """Skips events already recorded. A device's clock isn't trusted beyond a day."""
    now = datetime.now(UTC)
    await _add_events(
        ctx,
        [
            event.model_dump()
            | {
                "occurred_at": min(
                    max(event.occurred_at, now - CLOCK_LEEWAY), now + CLOCK_LEEWAY
                )
            }
            # Always in the same order, as views are.
            for event in sorted(batch.events, key=lambda event: event.event_id)
        ],
    )


async def _add_events(ctx: Context, events: list[dict[str, Any]]) -> None:
    """Nothing about the request itself is kept: no address, no device details."""
    if not events:
        return
    who = {"user_id": ctx.user_id, "device_id": ctx.device_id}
    await ctx.session.execute(
        insert(EventRow)
        .values([event | who for event in events])
        .on_conflict_do_nothing()
    )


COMPLETED = 0.9
"""A view that got this far reached the end, as in services/agents' metrics."""
CLOCK_LEEWAY = timedelta(days=1)


# --- Reports ---

HIDE_AFTER_REPORTS = 3
"""A comment reported by this many different users, before an admin has decided, is
hidden until an admin decides (ADR 0023, issue #100)."""


def _cannot_report_yourself(kind: str) -> Problem:
    return validation_failed(("/target_id", f"You can't report your own {kind}."))


async def _comment_target(ctx: UserContext, comment_id: UUID) -> None:
    """Raises unless the comment can be reported: not one's own."""
    row = (
        await ctx.session.execute(
            select(CommentRow.post_id, CommentRow.user_id)
            .join(PostRow, PostRow.id == CommentRow.post_id)
            .where(
                CommentRow.id == comment_id,
                CommentRow.deleted_at.is_(None),
                live_post(),
            )
        )
    ).one_or_none()
    if row is None:
        raise not_found("No comment with this id.")
    if row.user_id == ctx.me:
        raise _cannot_report_yourself("comment")


async def _username_target(ctx: UserContext, user_id: UUID) -> str:
    """The username as it is now, for a user who can be reported."""
    username = await ctx.session.scalar(
        select(UserRow.username).where(UserRow.id == user_id)
    )
    if username is None:
        raise not_found("No user with this id.")
    if user_id == ctx.me:
        raise _cannot_report_yourself("username")
    return username


async def create_report(
    ctx: UserContext, request: schemas.CreateReportRequest
) -> schemas.ReportReceipt:
    """Content by a blocked user can be reported too."""
    username = None
    if request.target_type == "username":
        if request.reason not in schemas.USERNAME_REASONS:
            raise validation_failed(
                ("/reason", "A username can only be reported for a moderation reason.")
            )
        username = await _username_target(ctx, request.target_id)
    elif request.target_type == "post":
        await require_post(ctx.session, request.target_id)
    else:
        await _comment_target(ctx, request.target_id)
        # Reports of one comment are counted one at a time. FOR NO KEY UPDATE conflicts
        # with itself (two third reports can't both miss each other) and not with the
        # FOR KEY SHARE that likes and replies take. Not lock_post: that is a shared lock.
        await ctx.session.execute(
            select(CommentRow.id)
            .where(CommentRow.id == request.target_id)
            .with_for_update(key_share=True)
        )
    statement = insert(ReportRow).values(
        id=uuid4(),
        user_id=ctx.me,
        reported_username=username,
        **request.model_dump(),
    )
    await ctx.session.execute(
        statement.on_conflict_do_update(
            index_elements=[
                ReportRow.user_id,
                ReportRow.target_type,
                ReportRow.target_id,
            ],
            set_={
                "reason": statement.excluded.reason,
                "details": statement.excluded.details,
                # The name as it is being reported now, if it was renamed since.
                "reported_username": statement.excluded.reported_username,
            },
            # A decided report keeps its outcome: reporting again doesn't reopen it.
            where=ReportRow.status == "received",
        )
    )
    row = (
        await ctx.session.execute(
            select(ReportRow).where(
                ReportRow.user_id == ctx.me,
                ReportRow.target_type == request.target_type,
                ReportRow.target_id == request.target_id,
            )
        )
    ).scalar_one()
    if request.target_type == "comment" and row.status == "received":
        await _hide_if_reported_enough(ctx, request.target_id)
    return _receipt(row)


async def _hide_if_reported_enough(ctx: UserContext, comment_id: UUID) -> None:
    reporters = await ctx.session.scalar(
        select(func.count(distinct(ReportRow.user_id))).where(
            ReportRow.target_type == "comment",
            ReportRow.target_id == comment_id,
            ReportRow.status == "received",
        )
    )
    if (reporters or 0) >= HIDE_AFTER_REPORTS:
        await ctx.session.execute(
            update(CommentRow)
            .where(
                CommentRow.id == comment_id,
                CommentRow.hidden_at.is_(None),
                CommentRow.deleted_at.is_(None),
            )
            .values(hidden_at=func.now())
        )


def _receipt(row: ReportRow) -> schemas.ReportReceipt:
    return schemas.ReportReceipt(
        id=row.id,
        target_type=row.target_type,  # type: ignore[arg-type]
        target_id=row.target_id,
        reason=row.reason,  # type: ignore[arg-type]
        status=row.status,  # type: ignore[arg-type]
        created_at=row.created_at,
    )


async def list_my_reports(
    ctx: UserContext, page: PageParams
) -> schemas.Page[schemas.ReportReceipt]:
    """The caller's own reports and where each stands, most recent first."""
    rows, next_cursor = await page_by_time(
        ctx.session,
        select(ReportRow).where(ReportRow.user_id == ctx.me),
        ReportRow.created_at,
        ReportRow.id,
        page,
    )
    return schemas.Page(
        items=[_receipt(row[0]) for row in rows], next_cursor=next_cursor
    )


# --- Blocks ---


async def set_blocked(ctx: UserContext, user_id: UUID, blocked: bool) -> None:
    if blocked and user_id == ctx.me:
        raise validation_failed(("/user_id", "You can't block yourself."))
    # Locked so the account can't be erased meanwhile.
    target = (
        select(UserRow.id)
        .where(UserRow.id == user_id)
        .with_for_update(read=True, key_share=True)
    )
    if await ctx.session.scalar(target) is None:
        raise not_found("No user with this id.")
    if blocked:
        await ctx.session.execute(
            insert(BlockRow)
            .values(blocker_id=ctx.me, blocked_id=user_id)
            .on_conflict_do_nothing()
        )
    else:
        await ctx.session.execute(
            delete(BlockRow).where(
                BlockRow.blocker_id == ctx.me, BlockRow.blocked_id == user_id
            )
        )


async def list_blocked(
    ctx: UserContext, page: PageParams
) -> schemas.Page[schemas.PublicUser]:
    query = (
        select(UserRow)
        .join(BlockRow, BlockRow.blocked_id == UserRow.id)
        .where(BlockRow.blocker_id == ctx.me)
    )
    rows, next_cursor = await page_by_time(
        ctx.session, query, BlockRow.created_at, UserRow.id, page
    )
    return schemas.Page(
        items=[public_user(row[0]) for row in rows], next_cursor=next_cursor
    )

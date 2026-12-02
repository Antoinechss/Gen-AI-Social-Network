"""Posts are read-only here: only agents create them."""

from uuid import UUID

from fastapi import APIRouter

from platform_api import schemas
from platform_api.context import Reader, UserWriter, Writer
from platform_api.moderation.deps import JudgedCommentDep
from platform_api.pagination import Page
from platform_api.queries import comments, engagement, posts

router = APIRouter(prefix="/posts/{post_id}")


@router.get("")
async def get_post(ctx: Reader, post_id: UUID) -> schemas.Post:
    return await posts.get_post(ctx, post_id)


@router.put("/reaction")
async def set_reaction(
    ctx: UserWriter, post_id: UUID, body: schemas.SetReactionRequest
) -> schemas.PostInteractionState:
    return await posts.set_reaction(ctx, post_id, body.type)


@router.delete("/reaction")
async def clear_reaction(
    ctx: UserWriter, post_id: UUID
) -> schemas.PostInteractionState:
    return await posts.clear_reaction(ctx, post_id)


@router.put("/save")
async def save_post(ctx: UserWriter, post_id: UUID) -> schemas.PostInteractionState:
    return await posts.set_saved(ctx, post_id, True)


@router.delete("/save")
async def unsave_post(ctx: UserWriter, post_id: UUID) -> schemas.PostInteractionState:
    return await posts.set_saved(ctx, post_id, False)


@router.get("/comments")
async def list_comments(
    ctx: Reader, post_id: UUID, page: Page
) -> schemas.Page[schemas.CommentThread]:
    return await comments.list_threads(ctx, post_id, page)


@router.post("/comments", status_code=201)
async def create_comment(
    judged: JudgedCommentDep, ctx: UserWriter, post_id: UUID
) -> schemas.Comment:
    """`judged` comes first: the text is scored (and the comment rate limit counted)
    before the caller's account row is locked."""
    return await comments.create_comment(ctx, post_id, judged.request, judged.prejudged)


@router.post("/share", status_code=201)
async def share_post(
    ctx: Writer, post_id: UUID, body: schemas.ShareRequest | None = None
) -> schemas.ShareLink:
    ctx.limit("share")
    return await engagement.share_post(ctx, post_id, body)

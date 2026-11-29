from uuid import UUID

from fastapi import APIRouter

from platform_api import schemas
from platform_api.context import Reader, UserWriter
from platform_api.pagination import Page
from platform_api.queries import comments

router = APIRouter(prefix="/comments/{comment_id}")


@router.get("/replies")
async def list_replies(
    ctx: Reader, comment_id: UUID, page: Page
) -> schemas.Page[schemas.Comment]:
    return await comments.list_replies(ctx, comment_id, page)


@router.delete("", status_code=204)
async def delete_comment(ctx: UserWriter, comment_id: UUID) -> None:
    await comments.delete_comment(ctx, comment_id)


@router.put("/like")
async def like_comment(ctx: UserWriter, comment_id: UUID) -> schemas.CommentLikeState:
    return await comments.set_liked(ctx, comment_id, True)


@router.delete("/like")
async def unlike_comment(ctx: UserWriter, comment_id: UUID) -> schemas.CommentLikeState:
    return await comments.set_liked(ctx, comment_id, False)

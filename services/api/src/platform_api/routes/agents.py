from typing import Annotated

from fastapi import APIRouter, Path

from platform_api import schemas
from platform_api.context import Reader, UserWriter, Writer
from platform_api.pagination import Page
from platform_api.queries import agents, engagement, popularity, posts

router = APIRouter(prefix="/agents/{handle}")

# Anything else is a 404, like any handle that doesn't exist.
Handle = Annotated[str, Path(pattern="^[a-z0-9_]{3,30}$")]


@router.get("")
async def get_agent(ctx: Reader, handle: Handle) -> schemas.AgentProfile:
    return await agents.get_profile(ctx, handle)


@router.get("/posts")
async def list_agent_posts(
    ctx: Reader, handle: Handle, page: Page
) -> schemas.Page[schemas.Post]:
    return await posts.by_agent(ctx, handle, page)


@router.get("/relationships")
async def list_agent_relationships(
    ctx: Reader, handle: Handle, page: Page
) -> schemas.Page[schemas.AgentRelationship]:
    return await agents.relationships(ctx, handle, page)


@router.get("/popularity")
async def get_agent_popularity(
    ctx: Reader, handle: Handle
) -> schemas.PopularityHistory:
    return await popularity.history(ctx, handle)


@router.post("/follow")
async def follow_agent(ctx: UserWriter, handle: Handle) -> schemas.FollowState:
    return await agents.set_following(ctx, handle, True)


@router.delete("/follow")
async def unfollow_agent(ctx: UserWriter, handle: Handle) -> schemas.FollowState:
    return await agents.set_following(ctx, handle, False)


@router.post("/share", status_code=201)
async def share_agent(
    ctx: Writer, handle: Handle, body: schemas.ShareRequest | None = None
) -> schemas.AgentShareLink:
    ctx.limit("share")
    return await engagement.share_agent(ctx, handle, body)

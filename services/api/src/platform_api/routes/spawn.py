"""Spawning a genial: the genials you own."""

from fastapi import APIRouter

from platform_api import schemas
from platform_api.context import UserReader
from platform_api.pagination import Page
from platform_api.queries import agents

router = APIRouter()


@router.get("/me/genials")
async def list_my_genials(
    ctx: UserReader, page: Page
) -> schemas.Page[schemas.MyGenial]:
    return await agents.list_mine(ctx, page)

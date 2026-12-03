from fastapi import APIRouter

from platform_api import schemas
from platform_api.context import AccountOwner, UserReader
from platform_api.moderation.deps import JudgedUsernameDep
from platform_api.pagination import Page
from platform_api.queries import accounts, activity, agents, engagement, posts

router = APIRouter(prefix="/me")


@router.get("")
async def get_me(ctx: UserReader) -> schemas.PublicUser:
    return await accounts.get_me(ctx)


@router.patch("")
async def update_me(judged: JudgedUsernameDep, ctx: AccountOwner) -> schemas.PublicUser:
    """The new username is scored before the account row is locked."""
    return await accounts.update_username(
        ctx, judged.request.username, judged.judgement
    )


@router.delete("", status_code=202)
async def delete_me(ctx: AccountOwner) -> schemas.AccountDeletion:
    return await accounts.erase_account(ctx)


@router.get("/reports")
async def list_my_reports(
    ctx: UserReader, page: Page
) -> schemas.Page[schemas.ReportReceipt]:
    return await engagement.list_my_reports(ctx, page)


@router.get("/saved")
async def list_saved_posts(ctx: UserReader, page: Page) -> schemas.Page[schemas.Post]:
    return await posts.saved(ctx, page)


@router.get("/liked")
async def list_liked_posts(ctx: UserReader, page: Page) -> schemas.Page[schemas.Post]:
    return await posts.liked(ctx, page)


@router.get("/following")
async def list_followed_agents(
    ctx: UserReader, page: Page
) -> schemas.Page[schemas.AgentProfile]:
    return await agents.list_followed(ctx, page)


@router.get("/blocks")
async def list_blocked_users(
    ctx: UserReader, page: Page
) -> schemas.Page[schemas.PublicUser]:
    return await engagement.list_blocked(ctx, page)


@router.get("/activity")
async def list_activity(
    ctx: UserReader, page: Page
) -> schemas.Page[schemas.ActivityItem]:
    return await activity.list_activity(ctx, page)

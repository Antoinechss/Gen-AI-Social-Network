from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from platform_api import schemas
from platform_api.context import (
    AccountEraser,
    AccountOwner,
    OutboxDep,
    SelfReader,
    SelfWriter,
    UserReader,
    UserWriter,
)
from platform_api.moderation.deps import JudgedUsernameDep
from platform_api.pagination import Page
from platform_api.problems import validation_failed
from platform_api.queries import (
    accounts,
    activity,
    agents,
    consent,
    email_flows,
    engagement,
    posts,
    push,
    restrictions,
    spawners,
)

router = APIRouter(prefix="/me")


@router.get("")
async def get_me(ctx: SelfReader) -> schemas.Me:
    return await accounts.get_me(ctx)


@router.put("/ai-consent")
async def give_ai_consent(
    body: schemas.AiConsentRequest, ctx: AccountOwner
) -> schemas.AiConsent:
    return await consent.give(ctx, body.version)


@router.delete("/ai-consent", status_code=204)
async def withdraw_ai_consent(ctx: AccountEraser) -> None:
    await consent.withdraw(ctx)


@router.post("/spawner-code")
async def redeem_spawner_code(
    body: schemas.RedeemSpawnerCodeRequest, ctx: UserWriter
) -> schemas.Me:
    return await spawners.redeem(ctx, body.code)


@router.patch("")
async def update_me(judged: JudgedUsernameDep, ctx: AccountOwner) -> schemas.PublicUser:
    """The new username is scored before the account row is locked."""
    return await accounts.update_username(
        ctx, judged.request.username, judged.judgement
    )


@router.post("/password")
async def change_password(
    body: schemas.ChangePasswordRequest, ctx: AccountOwner, outbox: OutboxDep
) -> schemas.UserSession:
    ctx.limit("password_change")
    return await accounts.change_password(ctx, body, outbox)


@router.post("/email", status_code=204)
async def change_email(
    body: schemas.ChangeEmailRequest, ctx: AccountOwner, outbox: OutboxDep
) -> None:
    ctx.limit("email_change")
    await email_flows.change_email(ctx, outbox, body)


@router.post("/email/code", status_code=204)
async def send_email_code(ctx: AccountOwner, outbox: OutboxDep) -> None:
    ctx.limit("email_code")
    await email_flows.send_code(ctx, outbox)


@router.post("/email/confirm")
async def confirm_email(
    body: schemas.ConfirmEmailRequest, ctx: AccountOwner, outbox: OutboxDep
) -> schemas.Me:
    ctx.limit("email_confirm")
    return await email_flows.confirm(ctx, outbox, body.code)


@router.delete("", status_code=202)
async def delete_me(ctx: AccountEraser) -> schemas.AccountDeletion:
    return await accounts.erase_account(ctx)


@router.put("/push-token", status_code=204)
async def register_push_token(body: schemas.PushTokenRequest, ctx: UserWriter) -> None:
    await push.register(ctx, body)


@router.delete("/push-token", status_code=204)
async def delete_push_token(
    token: Annotated[schemas.PushToken, Query()], ctx: UserWriter
) -> None:
    await push.remove(ctx, token)


@router.get("/reports")
async def list_my_reports(
    ctx: UserReader, page: Page
) -> schemas.Page[schemas.ReportReceipt]:
    return await engagement.list_my_reports(ctx, page)


@router.get("/restrictions")
async def list_my_restrictions(
    ctx: SelfReader, page: Page
) -> schemas.Page[schemas.Restriction]:
    return await restrictions.list_mine(ctx, page)


@router.post("/restrictions/{restriction_id}/appeal", status_code=202)
async def appeal_restriction(
    ctx: SelfWriter, restriction_id: UUID, body: schemas.AppealRequest
) -> schemas.Appeal:
    ctx.limit("appeal")
    return await restrictions.appeal(ctx, restriction_id, body)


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
    ctx: UserReader,
    page: Page,
    include: Annotated[str | None, Query(max_length=100)] = None,
) -> schemas.Page[schemas.ActivityItem]:
    kinds = {part.strip() for part in (include or "").split(",") if part.strip()}
    if not kinds <= {"popularity"}:
        raise validation_failed(("/include", "Only `popularity` can be included."))
    return await activity.list_activity(ctx, page, news="popularity" in kinds)

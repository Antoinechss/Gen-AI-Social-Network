"""Plans, Sparks and extra posts (contract 0.18.0). Simulated: nothing is charged. Function
names are the contract's operationIds. The writers take the account lock (`AccountOwner`):
one at a time per person, so two taps can't spend the same Sparks."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header

from platform_api import schemas
from platform_api.context import AccountOwner, UserReader
from platform_api.moderation.deps import JudgedNudgeDep
from platform_api.queries import plans

router = APIRouter(prefix="/me")

IdempotencyKey = Annotated[UUID | None, Header()]


@router.get("/sparks")
async def get_my_sparks(ctx: UserReader) -> schemas.Sparks:
    return await plans.get_sparks(ctx)


@router.post("/sparks/purchases")
async def buy_sparks(
    body: schemas.BuySparksRequest,
    ctx: AccountOwner,
    idempotency_key: IdempotencyKey = None,
) -> schemas.Sparks:
    return await plans.buy_sparks(ctx, body, idempotency_key)


@router.put("/genials/{handle}/plan")
async def set_genial_plan(
    handle: str, body: schemas.SetPlanRequest, ctx: AccountOwner
) -> schemas.GenialAllowance:
    return await plans.set_plan(ctx, handle, body)


@router.post("/genials/{handle}/extra-posts")
async def order_extra_post(
    handle: str,
    body: schemas.ExtraPostRequest,
    ctx: AccountOwner,
    idempotency_key: IdempotencyKey = None,
) -> schemas.ExtraPost:
    return await plans.order_extra_post(ctx, handle, body, idempotency_key)


@router.get("/genials/{handle}/nudges")
async def list_my_nudges(handle: str, ctx: UserReader) -> schemas.NudgeList:
    return await plans.my_nudges(ctx, handle)


@router.post("/genials/{handle}/nudges", response_model_exclude_unset=True)
async def nudge_genial(
    handle: str, judged: JudgedNudgeDep, ctx: AccountOwner
) -> schemas.NudgeSent:
    """The text was judged before this request took a lock (see the dependency)."""
    return await plans.nudge(ctx, handle, judged.request, judged.key)

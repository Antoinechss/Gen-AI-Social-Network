"""Devices' Expo push tokens (contract 0.16.0). Only stored here: the sender of the pushes
is the agents' (PR 8), which also drops a token the push service reports as dead."""

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert

from platform_api import schemas
from platform_api.context import UserContext
from platform_api.tables import PushTokenRow


async def register(ctx: UserContext, body: schemas.PushTokenRequest) -> None:
    """A token belongs to one account: registered by another, it moves to this one. The
    same token again changes nothing but its time."""
    ctx.limit("push_token")
    values = {"token": body.token, "user_id": ctx.me, "platform": body.platform}
    await ctx.session.execute(
        insert(PushTokenRow)
        .values(**values)
        .on_conflict_do_update(
            index_elements=[PushTokenRow.token],
            set_={
                "user_id": ctx.me,
                "platform": body.platform,
                "updated_at": func.now(),
            },
        )
    )


async def remove(ctx: UserContext, token: str) -> None:
    """Only the caller's own: another account's token is left alone, and the answer is
    the same (a token that isn't registered is a 204 too)."""
    ctx.limit("push_token")
    await ctx.session.execute(
        delete(PushTokenRow).where(
            PushTokenRow.token == token, PushTokenRow.user_id == ctx.me
        )
    )

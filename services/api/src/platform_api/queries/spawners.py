"""Who may spawn a genial (ADR 0048). A spawner redeemed a tester code, or was made one in
the admin tool; their allowance is 1 plus the bonus the owner granted. What is left is
derived, never counted: the allowance minus the spawns whose ticket is still `held` or
`consumed`. A spawn that fails, expires or is refunded has a `refunded` or `released`
ticket, so it gives its genial back without anything to update."""

import math
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api import schemas
from platform_api.context import UserContext
from platform_api.problems import (
    already_spawner,
    rate_limited,
    spawner_code_invalid,
    spawner_code_revoked,
    spawner_code_used,
)
from platform_api.queries import consent
from platform_api.queries.comments import public_user
from platform_api.tables import (
    SpawnerCodeAttemptRow,
    SpawnerCodeRow,
    SpawnerRow,
    SpawnRow,
    UserCredentialsRow,
    UserIdentityRow,
    UserRow,
)

BASE_ALLOWANCE = 1
"""Genials a spawner may make before any bonus."""
WRONG_TRIES = 5
WINDOW = timedelta(hours=1)
"""Wrong codes allowed in the window, per user (kept in the database, so a restart or a
second process doesn't reset it)."""
SPENT = ("held", "consumed")
"""Tickets that use up the allowance."""

_SHAPE = re.compile(r"GNL([A-Z0-9]{8})")


def normalise(code: str) -> str | None:
    """`GNL-7KQ2-X9D4` from however it was typed: case, spaces and dashes don't matter. None
    when it can't be a code."""
    plain = "".join(c for c in code.upper() if c.isalnum())
    found = _SHAPE.fullmatch(plain)
    return None if found is None else f"GNL-{found[1][:4]}-{found[1][4:]}"


async def spawns_left(session: AsyncSession, user_id: UUID) -> tuple[bool, int]:
    """(is a spawner, genials still to spawn). A user who isn't one has none."""
    bonus = await session.scalar(
        select(SpawnerRow.bonus).where(SpawnerRow.user_id == user_id)
    )
    if bonus is None:
        return False, 0
    spent = await session.scalar(
        select(func.count())
        .select_from(SpawnRow)
        .where(SpawnRow.user_id == user_id, SpawnRow.ticket.in_(SPENT))
    )
    return True, max(0, BASE_ALLOWANCE + bonus - (spent or 0))


async def me(session: AsyncSession, user_id: UUID) -> schemas.Me:
    is_spawner, left = await spawns_left(session, user_id)
    user = public_user(await session.get_one(UserRow, user_id))
    credentials = await session.get(UserCredentialsRow, user_id)
    # An account made with Apple has no password: its address is the one Apple verified.
    identity = (
        await session.execute(
            select(UserIdentityRow.email)
            .where(UserIdentityRow.user_id == user_id)
            .limit(1)
        )
    ).one_or_none()
    with_apple = identity is not None
    confirmed = with_apple or (
        credentials is not None and credentials.email_confirmed_at is not None
    )
    return schemas.Me(
        **user.model_dump(),
        # Their own, and only ever to them.
        email=credentials.email
        if credentials
        else (identity.email if identity else None),
        is_spawner=is_spawner,
        spawns_left=left,
        email_confirmed=confirmed,
        # An account from before confirmation, still unconfirmed: a reminder (ADR 0060).
        confirmation_prompt=credentials is not None
        and not confirmed
        and not credentials.confirmation_required,
        has_password=credentials is not None,
        ai_consent=await consent.current(session, user_id),
    )


async def redeem(ctx: UserContext, raw: str) -> schemas.Me:
    """One code, one person. Wrong tries are counted and committed before the answer, which
    rolls the request back; the code is taken with one conditional update, so two users can't
    share it, and a user who is already a spawner leaves it unused."""
    session = ctx.session
    if await session.scalar(
        select(SpawnerRow.user_id).where(SpawnerRow.user_id == ctx.me)
    ):
        raise already_spawner()
    await _refuse_guessing(session, ctx.me)
    code = normalise(raw)
    taken = None
    if code is not None:
        taken = await session.scalar(
            update(SpawnerCodeRow)
            .where(
                SpawnerCodeRow.code == code,
                SpawnerCodeRow.redeemed_by.is_(None),
                SpawnerCodeRow.revoked_at.is_(None),
            )
            .values(redeemed_by=ctx.me, redeemed_at=func.now())
            .returning(SpawnerCodeRow.id)
            .execution_options(synchronize_session=False)
        )
    if taken is None:
        problem = spawner_code_invalid()
        if code is not None:
            state = (
                await session.execute(
                    select(SpawnerCodeRow.revoked_at, SpawnerCodeRow.redeemed_at).where(
                        SpawnerCodeRow.code == code
                    )
                )
            ).one_or_none()
            if state is not None:
                problem = (
                    spawner_code_revoked()
                    if state[0] is not None
                    else spawner_code_used()
                )
        await _wrong_try(session, ctx.me)
        raise problem
    made = await session.scalar(
        insert(SpawnerRow)
        .values(user_id=ctx.me, source="code", code_id=taken)
        .on_conflict_do_nothing()
        .returning(SpawnerRow.user_id)
    )
    if made is None:  # a second redemption by the same user, at the same moment
        raise already_spawner()
    await session.execute(
        insert(SpawnerCodeAttemptRow).values(id=uuid4(), user_id=ctx.me, ok=True)
    )
    return await me(session, ctx.me)


async def _refuse_guessing(session: AsyncSession, user_id: UUID) -> None:
    now = datetime.now(UTC)
    wrong = list(
        await session.scalars(
            select(SpawnerCodeAttemptRow.created_at)
            .where(
                SpawnerCodeAttemptRow.user_id == user_id,
                SpawnerCodeAttemptRow.ok.is_(False),
                SpawnerCodeAttemptRow.created_at > now - WINDOW,
            )
            .order_by(SpawnerCodeAttemptRow.created_at)
        )
    )
    if len(wrong) >= WRONG_TRIES:
        # The count drops when the oldest wrong try still counted is an hour old.
        frees = wrong[len(wrong) - WRONG_TRIES] + WINDOW
        raise rate_limited(max(1, math.ceil((frees - now).total_seconds())))


async def _wrong_try(session: AsyncSession, user_id: UUID) -> None:
    """Counted before the problem rolls the request back."""
    await session.execute(
        insert(SpawnerCodeAttemptRow).values(id=uuid4(), user_id=user_id, ok=False)
    )
    await session.commit()

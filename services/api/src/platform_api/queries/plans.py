"""Plans, Sparks and what a genial may post (contract 0.18.0, ADR 0043).

Everything is simulated: nothing is charged. A plan is one weekly line per kind in
`platform.genial_entitlements` for 30 days; Sparks are a ledger per user (`sparks_ledger`),
and spending them writes a one-off credit line (an extra photo or video) or a nudge. The
agents read the lines every few minutes and write the claims (`entitlement_claims`): this
module never writes those, it only counts them to say what is left.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4, uuid5

from sqlalchemy import ColumnElement, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api import schemas
from platform_api.context import UserContext
from platform_api.problems import (
    genial_not_live,
    not_enough_sparks,
    not_found,
    purchases_disabled,
)
from platform_api.tables import (
    EntitlementClaimRow,
    GenialEntitlementRow,
    GenialNudgeRow,
    PersonaRow,
    PostRow,
    SparksLedgerRow,
    UserRow,
    deleted_genial,
    live_post,
)

Kind = Literal["photo", "video"]

WEEK = timedelta(days=7)
PLAN_DAYS = 30
"""A plan runs this long, then lapses: nothing renews it until there are real payments."""
PLANS: dict[str, dict[Kind, int]] = {
    "alive": {"photo": 2},
    "active": {"photo": 4, "video": 1},
    "star": {"photo": 7, "video": 3},
    "superstar": {"photo": 7, "video": 7},
}
"""Posts a week by plan. The same as services/agents' `entitlements.PLANS` (the agents
read the lines this module writes); a test compares them."""
PACKS = {"sparks-10": 10, "sparks-35": 35, "sparks-65": 65}
COSTS = {"nudge": 5, "photo": 5, "video": 40}
"""What Sparks buy. The app shows the same numbers (src/lib/plans.ts)."""
SpendReason = Literal["nudge", "photo", "video"]


def _running(now: datetime) -> list[ColumnElement[bool]]:
    return [
        GenialEntitlementRow.valid_from <= now,
        or_(
            GenialEntitlementRow.valid_until.is_(None),
            GenialEntitlementRow.valid_until > now,
        ),
    ]


def _window_start(valid_from: datetime, now: datetime) -> datetime:
    """The start of the 7-day window of a weekly line that `now` is in."""
    return valid_from + WEEK * max(0, (now - valid_from) // WEEK)


async def allowances(
    session: AsyncSession, persona_ids: Sequence[UUID], now: datetime
) -> dict[UUID, schemas.GenialAllowance]:
    """What each genial may post now: its running weekly lines less this week's unreleased
    claims, and its Sparks credits less the claims on them (the agents' own counting, see
    `genai_social.db.entitlements.PostgresEntitlements.standing`)."""
    if not persona_ids:
        return {}
    lines = (
        await session.scalars(
            select(GenialEntitlementRow).where(
                GenialEntitlementRow.persona_id.in_(persona_ids), *_running(now)
            )
        )
    ).all()
    claims = (
        await session.execute(
            select(
                EntitlementClaimRow.entitlement_id, EntitlementClaimRow.claimed_at
            ).where(
                EntitlementClaimRow.entitlement_id.in_([line.id for line in lines]),
                EntitlementClaimRow.released_at.is_(None),
                or_(
                    EntitlementClaimRow.entitlement_id.in_(
                        [line.id for line in lines if line.per_week is None]
                    ),
                    EntitlementClaimRow.claimed_at >= now - WEEK,
                ),
            )
        )
        if lines
        else None
    )
    taken: dict[UUID, list[datetime]] = defaultdict(list)
    for entitlement_id, claimed_at in claims or ():
        taken[entitlement_id].append(claimed_at)

    # While a plan runs the ticket's weekly photo does not add to it (ADR 0058): what the app
    # shows as left is what the agents will allow.
    planned = {line.persona_id for line in lines if line.source == "plan"}
    out: dict[UUID, schemas.GenialAllowance] = {}
    for persona_id in persona_ids:
        left: dict[tuple[bool, Kind], int] = defaultdict(int)  # (is credit, kind)
        plan: schemas.GenialPlan | None = None
        ticket: schemas.GenialTicket | None = None
        for line in lines:
            if line.persona_id != persona_id:
                continue
            kind: Kind = "video" if line.kind == "video" else "photo"
            if line.per_week is not None:
                start = _window_start(line.valid_from, now)
                used = sum(1 for at in taken[line.id] if start <= at < start + WEEK)
                if not (line.source == "ticket" and persona_id in planned):
                    left[(False, kind)] += max(0, line.per_week - used)
                if line.source == "plan" and line.source_ref in PLANS:
                    assert line.valid_until is not None
                    plan = schemas.GenialPlan(
                        name=line.source_ref,  # type: ignore[arg-type]
                        valid_until=line.valid_until,
                    )
                if line.source == "ticket" and kind == "photo" and line.valid_until:
                    ticket = schemas.GenialTicket(
                        photos_per_week=(ticket.photos_per_week if ticket else 0)
                        + line.per_week,
                        valid_until=max(
                            line.valid_until,
                            ticket.valid_until if ticket else line.valid_until,
                        ),
                    )
            else:
                left[(True, kind)] += max(0, (line.credits or 0) - len(taken[line.id]))
        out[persona_id] = schemas.GenialAllowance(
            plan=plan,
            ticket=ticket,
            photos_left=left[(False, "photo")],
            videos_left=left[(False, "video")],
            extra_photos=left[(True, "photo")],
            extra_videos=left[(True, "video")],
        )
    return out


async def balance(session: AsyncSession, user_id: UUID) -> int:
    return int(
        await session.scalar(
            select(func.coalesce(func.sum(SparksLedgerRow.delta), 0)).where(
                SparksLedgerRow.user_id == user_id
            )
        )
        or 0
    )


async def _lock_user(session: AsyncSession, user_id: UUID) -> None:
    """One writer at a time per person, so two taps can't spend the same Sparks."""
    await session.execute(
        select(UserRow.id).where(UserRow.id == user_id).with_for_update()
    )


async def _replayed(session: AsyncSession, user_id: UUID, key: UUID | None) -> bool:
    if key is None:
        return False
    return (
        await session.scalar(
            select(SparksLedgerRow.id).where(
                SparksLedgerRow.user_id == user_id,
                SparksLedgerRow.idempotency_key == key,
            )
        )
    ) is not None


async def owned_live_genial(session: AsyncSession, user_id: UUID, handle: str) -> UUID:
    """The id of a genial of this user that is public: a plan, Sparks extras and nudges
    are for those. Someone else's, or none, is a 404; one that waits for its intro's
    approval (or is archived) is a 409."""
    row = (
        await session.execute(
            select(
                PersonaRow.id, PersonaRow.published_at, PersonaRow.archived_at
            ).where(
                PersonaRow.handle == handle,
                PersonaRow.owner_user_id == user_id,
                ~deleted_genial(PersonaRow),  # gone for its owner too (ADR 0075)
            )
        )
    ).one_or_none()
    if row is None:
        raise not_found("No genial of yours with this handle.")
    if row.published_at is None or row.archived_at is not None:
        raise genial_not_live()
    persona_id: UUID = row.id
    return persona_id


def refuse_unless_purchasable(ctx: UserContext) -> None:
    """The alpha has no purchases: the team grants plans and Sparks (the admin tool)."""
    if not ctx.services.settings.simulated_purchases:
        raise purchases_disabled()


async def get_sparks(ctx: UserContext) -> schemas.Sparks:
    return schemas.Sparks(
        balance=await balance(ctx.session, ctx.me),
        purchases_enabled=ctx.services.settings.simulated_purchases,
    )


async def buy_sparks(
    ctx: UserContext, body: schemas.BuySparksRequest, key: UUID | None
) -> schemas.Sparks:
    """Simulated: the pack is added, nothing is charged. Only where the server allows it."""
    refuse_unless_purchasable(ctx)
    ctx.limit("sparks")
    await _lock_user(ctx.session, ctx.me)
    if not await _replayed(ctx.session, ctx.me, key):
        ctx.session.add(
            SparksLedgerRow(
                id=uuid4(),
                user_id=ctx.me,
                delta=PACKS[body.pack],
                reason="purchase",
                ref=body.pack,
                idempotency_key=key,
            )
        )
        await ctx.session.flush()
    return await get_sparks(ctx)


async def allowance_of(
    session: AsyncSession, persona_id: UUID, now: datetime
) -> schemas.GenialAllowance:
    return (await allowances(session, [persona_id], now))[persona_id]


async def set_plan(
    ctx: UserContext,
    handle: str,
    body: schemas.SetPlanRequest,
    *,
    now: datetime | None = None,
) -> schemas.GenialAllowance:
    """Start the plan now, for 30 days, in place of the one that runs. The same plan again
    changes nothing. Only where the server allows simulated purchases."""
    refuse_unless_purchasable(ctx)
    ctx.limit("sparks")
    now = now or datetime.now(UTC)
    await _lock_user(ctx.session, ctx.me)
    persona_id = await owned_live_genial(ctx.session, ctx.me, handle)
    running = (
        await ctx.session.scalars(
            select(GenialEntitlementRow).where(
                GenialEntitlementRow.persona_id == persona_id,
                GenialEntitlementRow.source == "plan",
                *_running(now),
            )
        )
    ).all()
    if not running or any(line.source_ref != body.plan for line in running):
        # Ended, not deleted: the claims on the old lines stay true.
        await ctx.session.execute(
            update(GenialEntitlementRow)
            .where(GenialEntitlementRow.id.in_([line.id for line in running]))
            .values(valid_until=now)
        )
        for kind, per_week in PLANS[body.plan].items():
            ctx.session.add(
                GenialEntitlementRow(
                    id=uuid4(),
                    persona_id=persona_id,
                    kind=kind,
                    per_week=per_week,
                    source="plan",
                    source_ref=body.plan,
                    valid_from=now,
                    valid_until=now + timedelta(days=PLAN_DAYS),
                )
            )
        await ctx.session.flush()
    return await allowance_of(ctx.session, persona_id, now)


async def _spend(
    ctx: UserContext, reason: SpendReason, handle: str, key: UUID | None
) -> UUID | None:
    """Take the cost from the balance; None when this key already did (a retry)."""
    await _lock_user(ctx.session, ctx.me)
    if await _replayed(ctx.session, ctx.me, key):
        return None
    persona_id = await owned_live_genial(ctx.session, ctx.me, handle)
    cost = COSTS[reason]
    held = await balance(ctx.session, ctx.me)
    if held < cost:
        raise not_enough_sparks(cost, held)
    ctx.session.add(
        SparksLedgerRow(
            id=uuid4(),
            user_id=ctx.me,
            delta=-cost,
            reason=reason,
            ref=handle,
            idempotency_key=key,
        )
    )
    return persona_id


async def order_extra_post(
    ctx: UserContext,
    handle: str,
    body: schemas.ExtraPostRequest,
    key: UUID | None,
    *,
    now: datetime | None = None,
) -> schemas.ExtraPost:
    """One more photo or video: a credit line the agents post at the next free slot."""
    ctx.limit("sparks")
    now = now or datetime.now(UTC)
    persona_id = await _spend(ctx, body.kind, handle, key)
    if persona_id is None:  # a retry: say where things stand
        persona_id = await owned_live_genial(ctx.session, ctx.me, handle)
    else:
        ctx.session.add(
            GenialEntitlementRow(
                id=uuid4(),
                persona_id=persona_id,
                kind=body.kind,
                credits=1,
                source="sparks",
                source_ref=f"{body.kind} for {COSTS[body.kind]} Sparks",
                valid_from=now,
            )
        )
        await ctx.session.flush()
    return schemas.ExtraPost(
        balance=await balance(ctx.session, ctx.me),
        allowance=await allowance_of(ctx.session, persona_id, now),
    )


async def nudge(
    ctx: UserContext, handle: str, body: schemas.NudgeRequest, key: UUID | None
) -> schemas.NudgeSent:
    """The text was judged before this request took a lock (the route's dependency)."""
    ctx.limit("sparks")
    persona_id = await _spend(ctx, "nudge", handle, key)
    # Named after the key, so that a retry finds the nudge it sent.
    nudge_id = uuid5(ctx.me, str(key)) if key else uuid4()
    if persona_id is not None:
        ctx.session.add(
            GenialNudgeRow(
                id=nudge_id,
                persona_id=persona_id,
                user_id=ctx.me,
                text=body.text.strip(),
            )
        )
        await ctx.session.flush()
    sparks = schemas.NudgeSent(**(await get_sparks(ctx)).model_dump())
    row = await ctx.session.get(GenialNudgeRow, nudge_id)
    if row is None:  # a key that sent no nudge: the field is left out
        return sparks
    archived = await ctx.session.scalar(
        select(PersonaRow.archived_at).where(PersonaRow.id == row.persona_id)
    )
    [sent] = await _shown_nudges(ctx.session, [row], archived is not None)
    return sparks.model_copy(update={"nudge": sent})


RECENT_NUDGES = 20


async def my_nudges(ctx: UserContext, handle: str) -> schemas.NudgeList:
    """The caller's last nudges to a genial of theirs, archived or not."""
    persona = (
        await ctx.session.execute(
            select(PersonaRow.id, PersonaRow.archived_at).where(
                PersonaRow.handle == handle, PersonaRow.owner_user_id == ctx.me
            )
        )
    ).one_or_none()
    if persona is None:
        raise not_found("No genial of yours with this handle.")
    rows = (
        await ctx.session.scalars(
            select(GenialNudgeRow)
            .where(
                GenialNudgeRow.persona_id == persona.id,
                GenialNudgeRow.user_id == ctx.me,
            )
            .order_by(GenialNudgeRow.created_at.desc(), GenialNudgeRow.id)
            .limit(RECENT_NUDGES)
        )
    ).all()
    return schemas.NudgeList(
        items=await _shown_nudges(ctx.session, rows, persona.archived_at is not None)
    )


def _nudge_state(row: GenialNudgeRow, archived: bool) -> schemas.NudgeState:
    """Published is published; an archived genial posts no more; else where the post run
    holding it has got."""
    if row.used_at is not None:
        return "posted"
    if archived:
        return "dropped"
    if row.stage is None:
        return "sent"
    return "taken" if row.stage == "taken" else "filming"


async def _shown_nudges(
    session: AsyncSession, rows: Sequence[GenialNudgeRow], archived: bool
) -> list[schemas.Nudge]:
    """`post_id` only of a post people can open."""
    posted = [row.post_id for row in rows if row.post_id is not None]
    live: set[UUID] = set()
    if posted:
        live = set(
            await session.scalars(
                select(PostRow.id).where(PostRow.id.in_(posted), live_post())
            )
        )
    return [
        schemas.Nudge(
            id=row.id,
            text=row.text,
            state=_nudge_state(row, archived),
            post_id=row.post_id if row.post_id in live else None,
            created_at=row.created_at,
        )
        for row in rows
    ]


async def can_spend(
    session: AsyncSession,
    user_id: UUID,
    handle: str,
    reason: SpendReason,
    key: UUID | None,
) -> bool:
    """For the judging dependency, before the paid call: False when this key already
    spent (nothing to judge); raises what the spend itself would (404, 409)."""
    if await _replayed(session, user_id, key):
        return False
    await owned_live_genial(session, user_id, handle)
    cost = COSTS[reason]
    held = await balance(session, user_id)
    if held < cost:
        raise not_enough_sparks(cost, held)
    return True

"""The Engine page (ADR 0061): what each genial did and what it cost, and the day's total
against the budget.

Read-only, from rows kept for other reasons: posts, replies, nudges, story versions, and the
ledger of paid calls. The one thing nothing kept was *why* a post run was dropped or failed;
`agent.post_run_reasons` holds it, written by the post workflow. A run from before that has
its outcome in the ledger and no reason, and the page says so rather than guess."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol

from sqlalchemy import Date, cast, func, select

from genai_social.db.agent_tables import (
    CostEventRow,
    PersonaRow,
    PostRunReasonRow,
    ReplyRow,
    StoryStateRow,
)
from genai_social.db.api_tables import GenialNudgeRow
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import PostRow
from genai_social.llm.budget import day_start

DAYS = 14
TOP_REASONS = 3
MAX_REASON = 160


@dataclass(frozen=True)
class Reason:
    outcome: str
    """`rejected` (at review), `dropped` (by the pipeline) or `failed`."""
    text: str
    count: int


@dataclass(frozen=True)
class EngineGenial:
    handle: str
    published: int
    rejected: int
    dropped: int
    failed: int
    replies: int
    nudges: int
    """Received."""
    nudges_taken: int
    """Of them, taken into account by the genial."""
    story_changes: int
    cost_usd: Decimal
    reasons: tuple[Reason, ...]
    unexplained: int
    """Dropped or failed runs with no recorded reason (before the reasons were kept)."""

    @property
    def cost_per_day(self) -> Decimal:
        return self.cost_usd / DAYS

    @property
    def cost_per_post(self) -> Decimal | None:
        return self.cost_usd / self.published if self.published else None


@dataclass(frozen=True)
class EngineDay:
    day: date
    cost_usd: Decimal
    published: int


@dataclass(frozen=True)
class Engine:
    since: date
    genials: tuple[EngineGenial, ...]
    days: tuple[EngineDay, ...]


class EngineStore(Protocol):
    async def engine(self, now: datetime) -> Engine: ...


def _count(rows: Any) -> dict[Any, int]:
    return {key: int(n) for key, n in rows}


class PostgresEngineStore:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def engine(self, now: datetime) -> Engine:
        today = day_start(now)
        since = today - timedelta(days=DAYS - 1)
        async with self._sessions() as session:
            personas = (
                await session.execute(
                    select(PersonaRow.id, PersonaRow.handle)
                    .where(PersonaRow.archived_at.is_(None))
                    .order_by(PersonaRow.handle)
                )
            ).all()

            async def per_persona(column: Any, *where: Any) -> dict[Any, int]:
                return _count(
                    await session.execute(
                        select(column, func.count()).where(*where).group_by(column)
                    )
                )

            published = await per_persona(
                PostRow.persona_id,
                PostRow.status == "published",
                PostRow.is_intro.is_(False),
                PostRow.published_at >= since,
            )
            rejected = await per_persona(
                PostRow.persona_id,
                PostRow.status == "rejected",
                PostRow.created_at >= since,
            )
            replies = await per_persona(
                ReplyRow.persona_id, ReplyRow.created_at >= since
            )
            nudges = await per_persona(
                GenialNudgeRow.persona_id, GenialNudgeRow.created_at >= since
            )
            taken = await per_persona(
                GenialNudgeRow.persona_id,
                GenialNudgeRow.created_at >= since,
                GenialNudgeRow.used_at.is_not(None),
            )
            story = await per_persona(
                StoryStateRow.persona_id,
                StoryStateRow.created_at >= since,
                StoryStateRow.version > 1,
            )
            runs = {
                (persona, outcome): int(n)
                for persona, outcome, n in await session.execute(
                    select(
                        CostEventRow.persona_id,
                        CostEventRow.outcome,
                        func.count(func.distinct(CostEventRow.run_id)),
                    )
                    .where(
                        CostEventRow.ts >= since,
                        CostEventRow.demo.is_(False),
                        CostEventRow.outcome.in_(("dropped", "failed")),
                        CostEventRow.persona_id.is_not(None),
                    )
                    .group_by(CostEventRow.persona_id, CostEventRow.outcome)
                )
            }
            costs = {
                persona: Decimal(total)
                for persona, total in await session.execute(
                    select(CostEventRow.persona_id, func.sum(CostEventRow.cost_usd))
                    .where(
                        CostEventRow.ts >= since,
                        CostEventRow.demo.is_(False),
                        CostEventRow.persona_id.is_not(None),
                    )
                    .group_by(CostEventRow.persona_id)
                )
            }
            reasons: dict[Any, list[Reason]] = {}
            why = func.left(PostRunReasonRow.reason, MAX_REASON).label("why")
            for persona, outcome, text, n in await session.execute(
                select(
                    PostRunReasonRow.persona_id,
                    PostRunReasonRow.outcome,
                    why,
                    func.count(),
                )
                .where(PostRunReasonRow.created_at >= since)
                .group_by(PostRunReasonRow.persona_id, PostRunReasonRow.outcome, why)
            ):
                reasons.setdefault(persona, []).append(Reason(outcome, text, int(n)))
            refusal = func.left(
                func.coalesce(PostRow.rejection_reason, ""), MAX_REASON
            ).label("refusal")
            for persona, text, n in await session.execute(
                select(PostRow.persona_id, refusal, func.count())
                .where(PostRow.status == "rejected", PostRow.created_at >= since)
                .group_by(PostRow.persona_id, refusal)
            ):
                reasons.setdefault(persona, []).append(
                    Reason("rejected", text or "no reason given", int(n))
                )

            day = cast(func.timezone("UTC", CostEventRow.ts), Date)
            spent = {
                d: Decimal(total)
                for d, total in await session.execute(
                    select(day, func.sum(CostEventRow.cost_usd))
                    .where(CostEventRow.ts >= since, CostEventRow.demo.is_(False))
                    .group_by(day)
                )
            }
            post_day = cast(func.timezone("UTC", PostRow.published_at), Date)
            made = _count(
                await session.execute(
                    select(post_day, func.count())
                    .where(
                        PostRow.status == "published",
                        PostRow.is_intro.is_(False),
                        PostRow.published_at >= since,
                    )
                    .group_by(post_day)
                )
            )

        genials = []
        for persona, handle in personas:
            own = sorted(
                reasons.get(persona, []), key=lambda r: (-r.count, r.outcome, r.text)
            )
            dropped = runs.get((persona, "dropped"), 0)
            failed = runs.get((persona, "failed"), 0)
            recorded = sum(r.count for r in own if r.outcome != "rejected")
            genials.append(
                EngineGenial(
                    handle=handle,
                    published=published.get(persona, 0),
                    rejected=rejected.get(persona, 0),
                    dropped=dropped,
                    failed=failed,
                    replies=replies.get(persona, 0),
                    nudges=nudges.get(persona, 0),
                    nudges_taken=taken.get(persona, 0),
                    story_changes=story.get(persona, 0),
                    cost_usd=costs.get(persona, Decimal(0)),
                    reasons=tuple(own[:TOP_REASONS]),
                    unexplained=max(dropped + failed - recorded, 0),
                )
            )
        window = [since.date() + timedelta(days=n) for n in range(DAYS)]
        return Engine(
            since=since.date(),
            genials=tuple(genials),
            days=tuple(
                EngineDay(d, spent.get(d, Decimal(0)), made.get(d, 0)) for d in window
            ),
        )


def over_budget(days: Sequence[EngineDay], daily_eur: Decimal, rate: Decimal) -> int:
    """Days of the window whose total is above the daily budget."""
    return sum(1 for d in days if d.cost_usd * rate > daily_eur)

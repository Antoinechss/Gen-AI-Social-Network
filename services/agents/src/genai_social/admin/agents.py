"""Agent pages and the decision timeline (issue #105, part of #60).

Every layer of an agent's memory (ADR 0019), its decision trace, and what an admin can
change: edit a canon fact, delete a memory item, rewrite or restore the story, and nudge
the agent with something that happened. Reads only read. Every change goes through
StoryStore, which keeps versions and applies the deletion rules, needs a reason, and is
logged in the decision trace as an admin action.

What's shown was written by models, from comments among other things: it is shown, never
interpreted.
"""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal, Protocol
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from genai_social.agents.reasoning.canon import CHECK_STEPS
from genai_social.agents.schemas.memory import (
    MAX_FACT_CHARS,
    DecisionRecord,
    NewEvent,
    StoryState,
)
from genai_social.db.agent_tables import (
    AudienceSignalRow,
    CanonFactRow,
    ChapterSummaryRow,
    DaySummaryRow,
    DecisionTraceRow,
    MemoryEventRow,
    MemoryHistoryRow,
    PersonaPauseRow,
    PersonaRow,
    RelationshipRow,
    StoryStateRow,
)
from genai_social.db.api_tables import GenialScoreRow, UserRow
from genai_social.db.engine import Sessions
from genai_social.db.entitlements import PostgresEntitlements
from genai_social.db.pauses import OWNER_PAUSED_BY
from genai_social.db.platform import PostgresPlatformClient
from genai_social.db.platform_tables import PostRow
from genai_social.db.sparks import PostgresSparks
from genai_social.db.spawn_tables import (
    EntitlementClaimRow,
    GenialEntitlementRow,
    SpawnRow,
)
from genai_social.db.story import PostgresStoryStore
from genai_social.entitlements import PLANS

EVENTS = 100
DAYS = 14
CHAPTERS = 8
SIGNALS = 30
CHANGES = 50
VERSIONS = 20
DECISIONS = 100
MAX_REASON_CHARS = 500
MAX_NUDGE_CHARS = 500
CLAIMS = 10
MAX_GRANT_SPARKS = 1000
MAX_PLAN_DAYS = 90
DEFAULT_PLAN_DAYS = 30

Deletable = Literal["canon", "event", "relationship", "signal"]


class AgentError(Exception):
    """A change that can't be made. The message is shown to the admin."""


class NoSuchAgent(LookupError):
    pass


FAILURE_WINDOW = timedelta(days=30)
RETIRED_STORY_FIELDS = frozenset({"mode", "topic_queue", "ingested_signals"})
"""Removed with story and topic modes (#179), but still in stories saved before."""


@dataclass(frozen=True)
class AgentLine:
    handle: str
    name: str
    status: str
    paused: bool = False
    """By the admin."""
    archived: bool = False
    """Archived (ADR 0035): hidden from the app, its schedules stay paused."""
    last_post_at: datetime | None = None
    """Its latest published post."""
    idle_days: int | None = None
    """Whole days since its latest published post, or since it was created if it has
    none: what the inactivity flag reads (None: not measured)."""
    archived_reason: str | None = None
    live: bool = False
    """Public (its intro was approved) and not archived."""
    spawned: bool = False
    """A person spawned it (a `platform.spawns` row points at it): it posts from its
    entitlements, not from a cadence."""
    owner: str | None = None
    """The owner's username, for a spawned genial."""
    intro: str | None = None
    """Its intro's state (`platform.spawns.intro_status`), for a spawned genial."""
    plan: str | None = None
    sparks: int | None = None
    """The owner's Sparks now."""
    posts_left: int | None = None
    """Posts its entitlements allow now, weekly lines and credits together."""


@dataclass(frozen=True)
class EntitlementLine:
    kind: str
    source: str
    ref: str | None
    per_week: int | None
    """Weekly lines. A credit line (Sparks) has `credits`."""
    credits: int | None
    left: int | None
    """In the current week, or of the credits; None for a line that has ended."""
    valid_from: datetime
    valid_until: datetime | None
    running: bool


@dataclass(frozen=True)
class ClaimLine:
    kind: str
    source: str
    claimed_at: datetime
    released_at: datetime | None


@dataclass(frozen=True)
class Grants:
    """What the team can give a spawned genial and its owner (the alpha has no purchases:
    API_SIMULATED_PURCHASES is off). Only a genial that has an owner has any."""

    owner_id: UUID
    owner: str
    """The owner's username."""
    sparks: int
    """Their Sparks now, granted or bought."""
    plan: str | None
    plan_until: datetime | None
    live: bool
    """Public and not archived: a plan can start only then (the same rule as the API's)."""
    intro: str | None = None
    """The spawn's intro state, and when the spawn was made."""
    spawned_at: datetime | None = None
    lines: Sequence["EntitlementLine"] = ()
    """What it may post: the lines running now, then the ones that ended in the last 30
    days."""
    claims: Sequence["ClaimLine"] = ()
    """Its latest post runs' claims."""


@dataclass(frozen=True)
class Memory:
    """One agent's page. Rows are as stored, newest first unless said otherwise."""

    agent: AgentLine
    core: dict[str, Any]
    story: StoryStateRow | None
    versions: Sequence[StoryStateRow]
    canon: Sequence[CanonFactRow]
    """Identity facts first, then the oldest."""
    relationships: Sequence[RelationshipRow]
    events: Sequence[MemoryEventRow]
    days: Sequence[DaySummaryRow]
    chapters: Sequence[ChapterSummaryRow]
    signals: Sequence[AudienceSignalRow]
    changes: Sequence[MemoryHistoryRow]
    pause: PersonaPauseRow | None = None
    """Set while the admin keeps the agent paused."""
    failed_checks: dict[str, int] = field(default_factory=dict)
    """Failed consistency checks in the last 30 days, by name."""
    grants: Grants | None = None
    popularity: GenialScoreRow | None = None
    """Its latest popularity score, with the parts and what was left out (ADR 0073)."""

    @property
    def side_characters(self) -> list[RelationshipRow]:
        return [r for r in self.relationships if r.kind == "side_character"]

    @property
    def others(self) -> list[RelationshipRow]:
        return [r for r in self.relationships if r.kind != "side_character"]

    @property
    def story_json(self) -> str:
        if self.story is None:
            return ""
        state = _without_retired(self.story.state)
        return json.dumps(state, indent=2, ensure_ascii=False)


@dataclass(frozen=True)
class Step:
    handle: str
    record: DecisionTraceRow


class AgentStore(Protocol):
    async def agents(self) -> Sequence[AgentLine]: ...

    async def memory(self, handle: str) -> Memory:
        """Raises NoSuchAgent."""
        ...

    async def timeline(
        self, handle: str | None, step: str | None, day: date | None
    ) -> Sequence[Step]:
        """The latest decisions that match, newest first."""
        ...

    async def step_names(self) -> Sequence[str]: ...

    async def edit_canon(
        self, handle: str, fact_id: UUID, text: str, reason: str, by: str
    ) -> None:
        """The changes raise NoSuchAgent, or AgentError and change nothing."""
        ...

    async def delete(
        self, handle: str, layer: Deletable, item_id: UUID, reason: str, by: str
    ) -> None: ...

    async def rewrite_story(
        self, handle: str, state: str, base: int, reason: str, by: str
    ) -> None:
        """`state` is a StoryState as JSON; `base` the version it was edited from."""
        ...

    async def restore_story(
        self, handle: str, version: int, reason: str, by: str
    ) -> None: ...

    async def nudge(self, handle: str, text: str, reason: str, by: str) -> None: ...

    async def grant_plan(
        self, handle: str, plan: str, days: int, reason: str, by: str
    ) -> None:
        """Start `plan` now for `days` on a public spawned genial, in place of the one
        that runs. Raises AgentError for a genial that has no owner or isn't public."""
        ...

    async def grant_sparks(
        self, handle: str, amount: int, reason: str, by: str, key: UUID | None = None
    ) -> None:
        """Give the owner of a spawned genial Sparks. The same `key` again adds nothing."""
        ...

    async def pause(self, handle: str, reason: str, by: str) -> None:
        """Record that the agent is paused. Repeating it keeps the first reason."""
        ...

    async def resume(self, handle: str, reason: str, by: str) -> str:
        """Lift the pause, and return the persona's status."""
        ...


def checked(value: str, what: str, limit: int) -> str:
    value = value.strip()
    if not value:
        raise AgentError(f"{what} is required.")
    if len(value) > limit:
        raise AgentError(f"{what} is at most {limit} characters.")
    return value


def _without_retired(story: Any) -> Any:
    """The story without its retired fields. Only the top level had any."""
    if not isinstance(story, dict):
        return story
    return {k: v for k, v in story.items() if k not in RETIRED_STORY_FIELDS}


def _unknown_keys(given: Any, known: Any, at: str = "") -> list[str]:
    """Keys the schema would silently drop, such as a misspelt one."""
    if isinstance(given, dict) and isinstance(known, dict):
        found = [f"{at}{key}" for key in given if key not in known]
        for key, value in given.items():
            if key in known:
                found += _unknown_keys(value, known[key], f"{at}{key}.")
        return found
    if isinstance(given, list) and isinstance(known, list):
        return [
            key
            for n, (one, other) in enumerate(zip(given, known, strict=False))
            for key in _unknown_keys(one, other, f"{at}{n}.")
        ]
    return []


def parse_story(text: str) -> StoryState:
    try:
        state = StoryState.model_validate_json(text)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'story'}: {e['msg']}"
            for e in exc.errors(include_input=False, include_url=False)[:5]
        )
        raise AgentError(
            f"The story doesn't fit its schema ({len(text):,} characters received): "
            f"{problems}"
        ) from None
    given = _without_retired(json.loads(text))
    if unknown := _unknown_keys(given, state.model_dump(mode="json")):
        raise AgentError(f"The story has no such field: {', '.join(unknown[:5])}")
    return state


Clock = Callable[[], datetime]


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _line(
    row: PersonaRow,
    paused: bool = False,
    last_post_at: datetime | None = None,
    now: datetime | None = None,
) -> AgentLine:
    name = row.data.get("core", {}).get("display_name", row.handle)
    idle = (
        None if now is None else max(0, (now - (last_post_at or row.created_at)).days)
    )
    return AgentLine(
        row.handle,
        name,
        row.status,
        paused,
        archived=row.archived_at is not None,
        last_post_at=last_post_at,
        idle_days=idle,
        archived_reason=row.archived_reason,
        live=row.published_at is not None and row.archived_at is None,
    )


class PostgresAgentStore:
    def __init__(
        self, sessions: Sessions, story: PostgresStoryStore, clock: Clock = _utcnow
    ) -> None:
        self._sessions = sessions
        self._story = story
        self._platform = PostgresPlatformClient(sessions)
        self._entitlements = PostgresEntitlements(sessions)
        self._sparks = PostgresSparks(sessions)
        self._clock = clock

    # --- Reads ---

    async def agents(self) -> Sequence[AgentLine]:
        async with self._sessions() as session:
            last = (
                select(
                    PostRow.persona_id,
                    func.max(PostRow.published_at).label("last_post_at"),
                )
                .where(PostRow.status == "published")
                .group_by(PostRow.persona_id)
                .subquery()
            )
            rows = await session.execute(
                select(PersonaRow, PersonaPauseRow.persona_id, last.c.last_post_at)
                .outerjoin(PersonaPauseRow, PersonaPauseRow.persona_id == PersonaRow.id)
                .outerjoin(last, last.c.persona_id == PersonaRow.id)
                .order_by(PersonaRow.handle)
            )
            personas = rows.all()
            intros = {
                persona_id: intro
                for persona_id, intro in await session.execute(
                    select(SpawnRow.persona_id, SpawnRow.intro_status).where(
                        SpawnRow.persona_id.is_not(None)
                    )
                )
            }
            owner_ids = [p.owner_user_id for p, _, _ in personas if p.owner_user_id]
            owners = {
                user_id: username
                for user_id, username in await session.execute(
                    select(UserRow.id, UserRow.username).where(
                        UserRow.id.in_(owner_ids)
                    )
                )
            }
        now = self._clock()
        lines = []
        for row, paused, last_post_at in personas:
            line = _line(row, paused is not None, last_post_at, now)
            if row.id in intros:
                line = await self._spawned(line, row, intros[row.id], owners, now)
            lines.append(line)
        return lines

    async def _spawned(
        self,
        line: AgentLine,
        row: PersonaRow,
        intro: str | None,
        owners: dict[UUID, str],
        now: datetime,
    ) -> AgentLine:
        owner_id = row.owner_user_id
        plan = await self._entitlements.running_plan(row.id, now)
        standing = await self._entitlements.standing(row.id, now)
        return replace(
            line,
            spawned=True,
            owner=owners.get(owner_id) if owner_id else None,
            intro=intro,
            plan=plan[0] if plan else None,
            sparks=await self._sparks.balance(owner_id) if owner_id else None,
            posts_left=standing.left,
        )

    async def _persona(self, session: AsyncSession, handle: str) -> PersonaRow:
        row = await session.scalar(
            select(PersonaRow).where(PersonaRow.handle == handle)
        )
        if row is None:
            raise NoSuchAgent(handle)
        return row

    async def memory(self, handle: str) -> Memory:
        async with self._sessions() as session:
            persona = await self._persona(session, handle)
            mine = persona.id

            async def rows(table, *order, limit=None, where=()):  # type: ignore[no-untyped-def]
                query = select(table).where(table.persona_id == mine, *where)
                return (
                    await session.scalars(query.order_by(*order).limit(limit))
                ).all()

            versions = await rows(
                StoryStateRow, StoryStateRow.version.desc(), limit=VERSIONS
            )
            pause = await session.get(PersonaPauseRow, mine)
            since = self._clock() - FAILURE_WINDOW
            failed = await session.execute(
                select(DecisionTraceRow.step, func.count())
                .where(
                    DecisionTraceRow.persona_id == mine,
                    DecisionTraceRow.step.in_(CHECK_STEPS),
                    DecisionTraceRow.at >= since,
                )
                .group_by(DecisionTraceRow.step)
                .order_by(DecisionTraceRow.step)
            )
            owner = (
                await session.get(UserRow, persona.owner_user_id)
                if persona.owner_user_id is not None
                else None
            )
            grants = await self._grants(persona, owner)
            popularity = await session.scalar(
                select(GenialScoreRow)
                .where(GenialScoreRow.persona_id == mine)
                .order_by(GenialScoreRow.hour.desc())
                .limit(1)
            )
            return Memory(
                grants=grants,
                popularity=popularity,
                failed_checks={step: count for step, count in failed},
                pause=pause,
                agent=_line(persona, pause is not None),
                core=persona.data.get("core", {}),
                story=versions[0] if versions else None,
                versions=versions,
                canon=await rows(
                    CanonFactRow,
                    CanonFactRow.identity.desc(),
                    CanonFactRow.created_at,
                    CanonFactRow.id,
                ),
                relationships=await rows(
                    RelationshipRow, RelationshipRow.kind, RelationshipRow.key_lower
                ),
                events=await rows(
                    MemoryEventRow,
                    MemoryEventRow.at.desc(),
                    limit=EVENTS,
                    where=(MemoryEventRow.deleted.is_(False),),
                ),
                days=await rows(DaySummaryRow, DaySummaryRow.day.desc(), limit=DAYS),
                chapters=await rows(
                    ChapterSummaryRow,
                    ChapterSummaryRow.week_start.desc(),
                    limit=CHAPTERS,
                ),
                signals=await rows(
                    AudienceSignalRow,
                    AudienceSignalRow.created_at.desc(),
                    limit=SIGNALS,
                ),
                changes=await rows(
                    MemoryHistoryRow,
                    MemoryHistoryRow.at.desc(),
                    MemoryHistoryRow.id.desc(),
                    limit=CHANGES,
                ),
            )

    async def timeline(
        self, handle: str | None, step: str | None, day: date | None
    ) -> Sequence[Step]:
        query = select(PersonaRow.handle, DecisionTraceRow).join(
            PersonaRow, PersonaRow.id == DecisionTraceRow.persona_id
        )
        if handle:
            query = query.where(PersonaRow.handle == handle)
        if step:
            query = query.where(DecisionTraceRow.step == step)
        if day:
            query = query.where(
                DecisionTraceRow.at >= datetime.combine(day, time.min, UTC),
                DecisionTraceRow.at <= datetime.combine(day, time.max, UTC),
            )
        query = query.order_by(
            DecisionTraceRow.at.desc(), DecisionTraceRow.id.desc()
        ).limit(DECISIONS)
        async with self._sessions() as session:
            return [Step(h, record) for h, record in await session.execute(query)]

    async def step_names(self) -> Sequence[str]:
        query = select(DecisionTraceRow.step).distinct().order_by(DecisionTraceRow.step)
        async with self._sessions() as session:
            return (await session.scalars(query)).all()

    # --- Changes ---

    async def _grants(
        self, persona: PersonaRow, owner: UserRow | None
    ) -> Grants | None:
        if owner is None:
            return None
        now = self._clock()
        plan = await self._entitlements.running_plan(persona.id, now)
        spawn, lines, claims = await self._entitlement_view(persona.id, now)
        return Grants(
            owner_id=owner.id,
            owner=owner.username,
            sparks=await self._sparks.balance(owner.id),
            plan=plan[0] if plan else None,
            plan_until=plan[1] if plan else None,
            live=persona.published_at is not None and persona.archived_at is None,
            intro=spawn.intro_status if spawn else None,
            spawned_at=spawn.created_at if spawn else None,
            lines=lines,
            claims=claims,
        )

    async def _entitlement_view(
        self, persona_id: UUID, now: datetime
    ) -> tuple[SpawnRow | None, list[EntitlementLine], list[ClaimLine]]:
        """The spawn behind a genial, its entitlement lines (running now first, then
        the ones that ended in the last 30 days) and its latest claims. Reads only."""
        left = {
            line.id: line.left
            for line in await self._entitlements.lines(persona_id, now)
        }
        async with self._sessions() as session:
            spawn = await session.scalar(
                select(SpawnRow).where(SpawnRow.persona_id == persona_id).limit(1)
            )
            rows = (
                await session.scalars(
                    select(GenialEntitlementRow)
                    .where(
                        GenialEntitlementRow.persona_id == persona_id,
                        (GenialEntitlementRow.valid_until.is_(None))
                        | (GenialEntitlementRow.valid_until > now - FAILURE_WINDOW),
                    )
                    .order_by(GenialEntitlementRow.valid_from.desc())
                )
            ).all()
            claims = (
                await session.execute(
                    select(EntitlementClaimRow, GenialEntitlementRow.source)
                    .join(
                        GenialEntitlementRow,
                        GenialEntitlementRow.id == EntitlementClaimRow.entitlement_id,
                    )
                    .where(EntitlementClaimRow.persona_id == persona_id)
                    .order_by(EntitlementClaimRow.claimed_at.desc())
                    .limit(CLAIMS)
                )
            ).all()
        lines = [
            EntitlementLine(
                kind=row.kind,
                source=row.source,
                ref=row.source_ref,
                per_week=row.per_week,
                credits=row.credits,
                left=left.get(row.id),
                valid_from=row.valid_from,
                valid_until=row.valid_until,
                running=row.id in left,
            )
            for row in rows
        ]
        lines.sort(key=lambda line: not line.running)
        return (
            spawn,
            lines,
            [
                ClaimLine(c.kind, source, c.claimed_at, c.released_at)
                for c, source in claims
            ],
        )

    async def _id(self, handle: str) -> UUID:
        async with self._sessions() as session:
            return (await self._persona(session, handle)).id

    async def _log(
        self,
        persona_id: UUID,
        step: str,
        reason: str,
        by: str,
        inputs: dict[str, Any],
    ) -> None:
        await self._story.record_decision(
            DecisionRecord(
                persona_id=persona_id,
                step=step,
                kind="admin_action",
                at=self._clock(),
                inputs=inputs,
                reasoning=reason,
                actor=by,
            )
        )

    async def edit_canon(
        self, handle: str, fact_id: UUID, text: str, reason: str, by: str
    ) -> None:
        text = checked(text, "The fact", MAX_FACT_CHARS)
        reason = checked(reason, "A reason", MAX_REASON_CHARS)
        persona_id = await self._id(handle)
        try:
            await self._story.edit_canon(persona_id, fact_id, text, by, reason)
        except KeyError:
            raise AgentError("This fact is gone.") from None
        await self._log(persona_id, "edit_canon", reason, by, {"id": str(fact_id)})

    async def delete(
        self, handle: str, layer: Deletable, item_id: UUID, reason: str, by: str
    ) -> None:
        reason = checked(reason, "A reason", MAX_REASON_CHARS)
        persona_id = await self._id(handle)
        if layer == "relationship":
            async with self._sessions() as session:
                row = await session.scalar(
                    select(RelationshipRow).where(
                        RelationshipRow.id == item_id,
                        RelationshipRow.persona_id == persona_id,
                    )
                )
            if row is not None and row.kind == "agent":
                # The public copy first: if what follows fails, the item is still
                # listed and deleting it again finishes.
                await self._platform.delete_agent_relationship(persona_id, row.key)
        # The store logs the deletion itself.
        if not await self._story.delete_memory(persona_id, layer, item_id, by, reason):
            raise AgentError("This item is gone already.")

    async def rewrite_story(
        self, handle: str, state: str, base: int, reason: str, by: str
    ) -> None:
        reason = checked(reason, "A reason", MAX_REASON_CHARS)
        persona_id = await self._id(handle)
        latest = await self._story.story_state(persona_id)
        story = parse_story(state)
        if (latest.version if latest else 0) != base:
            raise AgentError(
                "The story changed while you were editing it: reload the page."
            )
        # An edit is still made from what the version it started from was made from.
        sources = latest.sources if latest else ()
        saved = await self._story.save_story_state(
            persona_id, story, by, reason, sources
        )
        await self._log(
            persona_id, "rewrite_story", reason, by, {"version": saved.version}
        )

    async def restore_story(
        self, handle: str, version: int, reason: str, by: str
    ) -> None:
        reason = checked(reason, "A reason", MAX_REASON_CHARS)
        persona_id = await self._id(handle)
        history = await self._story.story_history(persona_id)
        found = next((v for v in history if v.version == version), None)
        if found is None:
            raise AgentError("There's no such version.")
        # A copy of a stale version made after the deletion isn't marked stale itself:
        # it shares what it was made from. One without sources may be such a copy too
        # (copies made before they carried their sources).
        earlier = [v for v in history if v.stale and v.version < version]
        if found.stale or (
            set(found.sources) & {i for v in earlier for i in v.sources}
            if found.sources
            else earlier
        ):
            raise AgentError(
                "This version was made from something since deleted: it can't come back."
            )
        saved = await self._story.save_story_state(
            persona_id, found.state, by, reason, found.sources
        )
        await self._log(
            persona_id,
            "restore_story",
            reason,
            by,
            {"restored": version, "version": saved.version},
        )

    async def nudge(self, handle: str, text: str, reason: str, by: str) -> None:
        text = checked(text, "What happened", MAX_NUDGE_CHARS)
        reason = checked(reason, "A reason", MAX_REASON_CHARS)
        persona_id = await self._id(handle)
        event = await self._story.add_event(
            persona_id, NewEvent(kind="nudge", text=text, at=self._clock())
        )
        assert event is not None  # it has no key, so it's always stored
        await self._log(persona_id, "nudge", reason, by, {"id": str(event.event_id)})

    async def _owned(self, handle: str) -> tuple[PersonaRow, UUID]:
        async with self._sessions() as session:
            persona = await self._persona(session, handle)
        if persona.owner_user_id is None:
            raise AgentError(
                f"@{handle} has no owner: plans and Sparks are for a genial a person spawned."
            )
        return persona, persona.owner_user_id

    async def grant_plan(
        self, handle: str, plan: str, days: int, reason: str, by: str
    ) -> None:
        reason = checked(reason, "A reason", MAX_REASON_CHARS)
        if plan not in PLANS:
            raise AgentError(f"The plans are {', '.join(PLANS)}.")
        if not 1 <= days <= MAX_PLAN_DAYS:
            raise AgentError(f"A plan lasts 1 to {MAX_PLAN_DAYS} days.")
        persona, _ = await self._owned(handle)
        if persona.published_at is None or persona.archived_at is not None:
            raise AgentError(
                f"@{handle} isn't public yet (or is archived): approve its intro first, "
                "or its plan would run out before it posts."
            )
        await self._entitlements.start_plan(
            persona.id, plan, self._clock(), days, ref=plan
        )
        await self._log(
            persona.id, "grant_plan", reason, by, {"plan": plan, "days": days}
        )

    async def grant_sparks(
        self, handle: str, amount: int, reason: str, by: str, key: UUID | None = None
    ) -> None:
        reason = checked(reason, "A reason", MAX_REASON_CHARS)
        if not 1 <= amount <= MAX_GRANT_SPARKS:
            raise AgentError(f"Give 1 to {MAX_GRANT_SPARKS} Sparks at a time.")
        persona, owner_id = await self._owned(handle)
        added = await self._sparks.grant(owner_id, amount, f"{reason} (by {by})", key)
        if added:
            await self._log(
                persona.id,
                "grant_sparks",
                reason,
                by,
                {"sparks": amount, "owner": str(owner_id)},
            )

    async def pause(self, handle: str, reason: str, by: str) -> None:
        reason = checked(reason, "A reason", MAX_REASON_CHARS)
        persona_id = await self._id(handle)
        async with self._sessions.begin() as session:
            added = await session.scalar(
                insert(PersonaPauseRow)
                .values(
                    persona_id=persona_id,
                    reason=reason,
                    paused_by=by,
                    paused_at=self._clock(),
                )
                # The team's pause takes over an owner's, so the owner can't lift it
                # (ADR 0076); another admin's pause stays as it was.
                .on_conflict_do_update(
                    index_elements=[PersonaPauseRow.persona_id],
                    set_={
                        "reason": reason,
                        "paused_by": by,
                        "paused_at": self._clock(),
                    },
                    where=PersonaPauseRow.paused_by == OWNER_PAUSED_BY,
                )
                .returning(PersonaPauseRow.persona_id)
            )
        if added is not None:
            await self._log(persona_id, "pause", reason, by, {})

    async def resume(self, handle: str, reason: str, by: str) -> str:
        reason = checked(reason, "A reason", MAX_REASON_CHARS)
        async with self._sessions() as session:
            persona = await self._persona(session, handle)
        if persona.archived_at is not None:
            # Resuming would restart its schedules: only `personas unarchive` does that.
            raise AgentError(
                f"@{handle} is archived: unarchive it first "
                "(docs/runbooks/archive-genials.md)."
            )
        async with self._sessions.begin() as session:
            lifted = await session.scalar(
                delete(PersonaPauseRow)
                .where(PersonaPauseRow.persona_id == persona.id)
                .returning(PersonaPauseRow.persona_id)
            )
        if lifted is not None:
            await self._log(persona.id, "resume", reason, by, {})
        return persona.status

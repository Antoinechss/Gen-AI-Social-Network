"""The Today page's "Coming up" block: what each genial posts next. Read-only: it
describes the post schedules and reads rows; it claims no video day and calls no model.

The time and the pause come from the genial's Temporal post schedule. The format and the
idea are what Plan would pick (agents/reasoning/steps.py) if the run started on things as
they are now: the same storyline rules, applied to the date of the next run."""

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal, Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from temporalio.client import Client
from temporalio.service import RPCError, RPCStatusCode

from genai_social.agents.reasoning.storyline import (
    VIDEOS_PER_DAY,
    VIDEOS_PER_WEEK,
    next_idea,
    next_turn,
    turn_due,
    wants_video,
)
from genai_social.agents.schemas.memory import StoryState
from genai_social.agents.workflows.schedules import ADMIN_PAUSE_NOTE, schedule_ids
from genai_social.db.agent_tables import (
    PersonaPauseRow,
    PersonaRow,
    StoryStateRow,
    VideoDayRow,
)
from genai_social.db.engine import Sessions
from genai_social.db.entitlements import PostgresEntitlements
from genai_social.db.platform_tables import PostRow
from genai_social.db.spawn_tables import SpawnRow
from genai_social.db.video_days import monday
from genai_social.entitlements import choose

PARIS = ZoneInfo("Europe/Paris")
TEMPORAL_TIMEOUT_S = 5.0
"""Today must load even when Temporal doesn't answer."""

Format = Literal["photo", "video"]


@dataclass(frozen=True)
class PostSchedule:
    next_at: datetime | None
    """With the jitter already applied: when the run starts."""
    paused: bool
    note: str
    running: bool
    """A post run is still open, so the schedule skips a tick (overlap policy SKIP)."""


class SchedulesUnavailable(Exception):
    pass


class PostSchedules(Protocol):
    async def read(self, handles: Sequence[str]) -> Mapping[str, PostSchedule | None]:
        """None for a genial with no post schedule. Raises SchedulesUnavailable."""
        ...


class TemporalPostSchedules:
    def __init__(
        self,
        connect: Callable[[], Awaitable[Client]],
        timeout_s: float = TEMPORAL_TIMEOUT_S,
    ) -> None:
        self._connect = connect
        self._timeout = timeout_s
        self._client: Client | None = None
        self._lock = asyncio.Lock()

    async def read(self, handles: Sequence[str]) -> Mapping[str, PostSchedule | None]:
        try:
            async with asyncio.timeout(self._timeout):
                async with self._lock:
                    if self._client is None:
                        self._client = await self._connect()
                client = self._client
                found = await asyncio.gather(*(self._one(client, h) for h in handles))
        except (RPCError, RuntimeError, OSError) as exc:  # TimeoutError is an OSError
            raise SchedulesUnavailable from exc
        return dict(zip(handles, found, strict=True))

    @staticmethod
    async def _one(client: Client, handle: str) -> PostSchedule | None:
        post_id = schedule_ids(handle)[0]
        try:
            description = await client.get_schedule_handle(post_id).describe()
        except RPCError as exc:
            if exc.status != RPCStatusCode.NOT_FOUND:
                raise
            return None
        state, info = description.schedule.state, description.info
        times = info.next_action_times
        return PostSchedule(
            next_at=times[0] if times else None,
            paused=state.paused,
            note=state.note or "",
            running=bool(info.running_actions),
        )


@dataclass(frozen=True)
class Planning:
    """What the database knows about a genial's next post."""

    persona_id: UUID
    handle: str
    display_name: str
    persona_status: str
    admin_paused: bool
    story: StoryState | None
    """The latest story, unless it is stale or unreadable: then Plan ignores it."""
    story_stale: bool
    starter_ideas: tuple[str, ...]
    submitted_posts: int
    waiting_for_review: bool
    spawned: bool = False
    """A person spawned it: no post schedule, it posts when its entitlements allow."""
    published: bool = True
    """Public: false while its intro waits for the owner's approval."""
    entitled_left: int = 0
    """Posts its entitlements allow now (spawned genials only)."""
    entitled_kind: Format | None = None
    """What the next claim would make (a Sparks credit first, then by the week's lines)."""


@dataclass(frozen=True)
class VideoDay:
    persona_id: UUID
    day: date


class UpcomingStore(Protocol):
    async def planning(
        self, now: datetime
    ) -> tuple[Sequence[Planning], Sequence[VideoDay]]:
        """Every genial, and the video days claimed from this week's Monday on."""
        ...


def _story(row: StoryStateRow | None) -> StoryState | None:
    if row is None or row.stale:
        return None
    try:
        return StoryState.model_validate(row.state)
    except ValidationError:  # Plan goes on without it too
        return None


class PostgresUpcomingStore:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def planning(
        self, now: datetime
    ) -> tuple[Sequence[Planning], Sequence[VideoDay]]:
        # Rows are read as they are: loading them through the persona repository could
        # upgrade (write) one.
        personas = (
            select(PersonaRow, PersonaPauseRow.persona_id)
            .outerjoin(PersonaPauseRow, PersonaPauseRow.persona_id == PersonaRow.id)
            .where(PersonaRow.archetype == "embodied", PersonaRow.archived_at.is_(None))
            .order_by(PersonaRow.handle)
        )
        stories = (
            select(StoryStateRow)
            .ext(distinct_on(StoryStateRow.persona_id))
            .order_by(StoryStateRow.persona_id, StoryStateRow.version.desc())
        )
        posts = select(
            PostRow.persona_id,
            func.count(),
            func.count().filter(PostRow.status == "pending_review"),
        ).group_by(PostRow.persona_id)
        days = select(VideoDayRow).where(VideoDayRow.day >= monday(now.date()))
        async with self._sessions() as session:
            rows = (await session.execute(personas)).all()
            latest = {row.persona_id: row for row in await session.scalars(stories)}
            counts = {
                persona_id: (submitted, waiting)
                for persona_id, submitted, waiting in await session.execute(posts)
            }
            claimed = [
                VideoDay(row.persona_id, row.day) for row in await session.scalars(days)
            ]
            spawned = set(
                await session.scalars(
                    select(SpawnRow.persona_id).where(SpawnRow.persona_id.is_not(None))
                )
            )
        entitlements = PostgresEntitlements(self._sessions)
        genials = []
        for row, paused in rows:
            core = row.data["core"]
            story = latest.get(row.id)
            submitted, waiting = counts.get(row.id, (0, 0))
            lines = await entitlements.lines(row.id, now) if row.id in spawned else []
            first = choose(lines)
            genials.append(
                Planning(
                    persona_id=row.id,
                    handle=row.handle,
                    display_name=core["display_name"],
                    persona_status=row.status,
                    admin_paused=paused is not None,
                    story=_story(story),
                    story_stale=story is not None and story.stale,
                    starter_ideas=tuple(
                        str(i) for i in core.get("starter_post_ideas", ())
                    ),
                    submitted_posts=submitted,
                    waiting_for_review=waiting > 0,
                    spawned=row.id in spawned,
                    published=row.published_at is not None,
                    entitled_left=sum(line.left for line in lines),
                    entitled_kind=first.kind if first else None,
                )
            )
        return genials, claimed


@dataclass(frozen=True)
class ComingUp:
    handle: str
    display_name: str
    next_at: datetime | None
    """In Europe/Paris. None if paused, without a schedule or not measured."""
    format: Format | None
    idea: str | None
    """None: no idea is set, the model picks one."""
    idea_source: str
    level: Literal["ok", "close"]
    status: str
    detail: str = ""


def _idea(genial: Planning) -> tuple[str | None, str]:
    """As Plan chooses: the season's next turn when it is due, else outline item 1, else
    the nth starter idea."""
    if genial.story is not None:
        turn = next_turn(genial.story)
        if turn and turn_due(genial.story):
            return turn.what, "next turn of its season"
        if idea := next_idea(genial.story):
            return idea, "story outline"
    done = genial.submitted_posts
    stale = "the story is being remade; " if genial.story_stale else ""
    if done < len(genial.starter_ideas):
        return genial.starter_ideas[done], f"{stale}starter idea {done + 1}"
    return None, f"{stale}no idea set: the plan picks one"


def _entitled_status(genial: Planning) -> tuple[Literal["ok", "close"], str, str]:
    """A spawned genial has no post schedule: the platform schedule starts its run when
    its entitlements have room and it is inside its active hours."""
    if not genial.published:
        return "close", "Hidden", "its intro waits for the owner's approval"
    if genial.admin_paused or genial.persona_status != "active":
        return "close", "Paused", f"persona status: {genial.persona_status}"
    if genial.entitled_left <= 0:
        return "close", "No posts left", "its ticket, plan and Sparks are used up"
    what = "a post waits for review" if genial.waiting_for_review else ""
    detail = f"{genial.entitled_left} left; starts within minutes of its active hours"
    return "ok", "Entitled", f"{what}: {detail}" if what else detail


def _status(
    genial: Planning, schedule: PostSchedule | None, measured: bool
) -> tuple[Literal["ok", "close"], str, str]:
    if genial.spawned:
        return _entitled_status(genial)
    if genial.persona_status != "active":
        return "close", "Paused", f"persona status: {genial.persona_status}"
    if not measured:
        if genial.admin_paused:
            return "close", "Paused", ADMIN_PAUSE_NOTE
        return "close", "Not measured", "the schedules can't be read"
    if schedule is None:
        return "close", "No schedule", "it has no post schedule"
    if schedule.paused:
        return "close", "Paused", schedule.note
    if genial.admin_paused:
        return "close", "Check", "paused by the admin, but its schedule still runs"
    if schedule.running:
        what = (
            "a post waits for review"
            if genial.waiting_for_review
            else "a post run is in progress"
        )
        return "close", "May skip", f"{what}: this run is skipped if it is still open"
    return "ok", "Scheduled", ""


def _runs_at(genial: Planning, schedule: PostSchedule | None) -> datetime | None:
    if schedule is None or schedule.paused or genial.persona_status != "active":
        return None
    return schedule.next_at


def coming_up(
    genials: Sequence[Planning],
    schedules: Mapping[str, PostSchedule | None] | None,
    video_days: Sequence[VideoDay],
) -> list[ComingUp]:
    """One line per genial, the next to run first. `schedules` is None when Temporal
    can't be read: times and formats are then not measured."""
    found = {
        g.handle: None if schedules is None else schedules.get(g.handle)
        for g in genials
    }
    times = {
        g.handle: None if g.spawned else _runs_at(g, found[g.handle]) for g in genials
    }
    far = datetime.max.replace(tzinfo=UTC)
    ordered = sorted(genials, key=lambda g: (times[g.handle] or far, g.handle))
    claimed = set(video_days)
    lines = []
    for genial in ordered:
        at = times[genial.handle]
        chosen: Format | None = genial.entitled_kind if genial.spawned else None
        if at is not None:
            day = at.astimezone(UTC).date()  # the calendar's days are UTC's
            mine = sorted(
                v.day
                for v in claimed
                if v.persona_id == genial.persona_id and monday(day) <= v.day <= day
            )
            chosen = "photo"
            if day in mine:
                chosen = "video"
            elif (
                wants_video(genial.story, day, mine)
                and len(mine) < VIDEOS_PER_WEEK
                and sum(v.day == day for v in claimed) < VIDEOS_PER_DAY
            ):
                chosen = "video"
                # Runs claim in the order they start: later ones see this one.
                claimed.add(VideoDay(genial.persona_id, day))
        idea, source = _idea(genial)
        level, status, detail = _status(
            genial, found[genial.handle], schedules is not None
        )
        lines.append(
            ComingUp(
                handle=genial.handle,
                display_name=genial.display_name,
                next_at=at.astimezone(PARIS) if at else None,
                format=chosen,
                idea=idea,
                idea_source=source,
                level=level,
                status=status,
                detail=detail,
            )
        )
    return lines

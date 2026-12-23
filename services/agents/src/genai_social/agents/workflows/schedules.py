"""Temporal Schedules: post-{handle}, engage-{handle} and reflect-{handle} for each
persona, plus two for the whole platform: post metrics and the public media sync.

All times are UTC. The active window is [start, end) of `active_hours_utc`; when
start > end it runs overnight, and start == end means the whole day.
"""

from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal
from uuid import UUID

from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleAlreadyRunningError,
    ScheduleCalendarSpec,
    ScheduleIntervalSpec,
    ScheduleOverlapPolicy,
    SchedulePolicy,
    ScheduleRange,
    ScheduleSpec,
    ScheduleState,
    ScheduleUpdate,
    ScheduleUpdateInput,
)
from temporalio.service import RPCError, RPCStatusCode

from genai_social.agents.schemas.loop import EngagementConfig
from genai_social.agents.schemas.persona import Cadence, Persona
from genai_social.agents.workflows.common import TASK_QUEUE
from genai_social.agents.workflows.engagement_workflow import EngagementWorkflow
from genai_social.agents.workflows.entitlement_workflow import EntitledPostsWorkflow
from genai_social.agents.workflows.genial_requests_workflow import (
    GenialRequestsWorkflow,
)
from genai_social.agents.workflows.media_sync_workflow import MediaSyncWorkflow
from genai_social.agents.workflows.metrics_workflow import MetricsWorkflow
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.agents.workflows.reflection_workflow import ReflectionWorkflow
from genai_social.agents.workflows.spawn_workflow import SpawnDispatchWorkflow
from genai_social.places.timezones import home_zone

MINUTES_PER_DAY = 24 * 60
SCHEDULE_PREFIXES = ("post-", "engage-", "reflect-")
METRICS_SCHEDULE_ID = "platform-metrics"
"""Not a persona's (no such prefix), so it's never an orphan and never pruned."""
METRICS_EVERY = timedelta(minutes=15)
MEDIA_SYNC_SCHEDULE_ID = "platform-media"
SPAWN_DISPATCH_SCHEDULE_ID = "platform-spawn-dispatch"
SPAWN_DISPATCH_EVERY = timedelta(seconds=10)
"""Claims the phases the API queued for spawning genials (docs/plans/spawn-wiring.md). It is
always on: the `spawns` switch in the database decides whether it does anything."""
GENIAL_REQUESTS_SCHEDULE_ID = "platform-genial-requests"
GENIAL_REQUESTS_EVERY = timedelta(minutes=1)
"""Carries out what owners asked of their genials (ADR 0075): the API writes a row, as it
can't reach Temporal. Always on: erasing a genial its owner deleted can't wait for a switch."""
ENTITLED_POSTS_SCHEDULE_ID = "platform-entitled-posts"
ENTITLED_POSTS_EVERY = timedelta(minutes=5)
"""Starts the post runs of the spawned genials that are due by their entitlements (ADR
0043). A spawned genial has no `post-` schedule: the API can't talk to Temporal, so a
purchase can't change one, but a purchase is a row, and this reads it. Always on: the
activity does nothing unless GENAI_SCHEDULES_ENABLED."""
MEDIA_SYNC_EVERY = timedelta(minutes=5)
"""The longest a post removed outside `genai_social.media remove` stays loadable."""

HourMinute = tuple[int, int]


def schedule_ids(handle: str) -> tuple[str, str, str]:
    return f"post-{handle}", f"engage-{handle}", f"reflect-{handle}"


# --- Times (pure) ---


def active_window(cadence: Cadence) -> tuple[int, int]:
    """(start minute of day, window length in minutes)."""
    start, end = cadence.active_hours_utc
    hours = (end - start) % 24 or 24
    return start * 60, hours * 60


def _at(minute_of_day: float) -> HourMinute:
    minute = int(minute_of_day) % MINUTES_PER_DAY
    return divmod(minute, 60)


def posting_times(cadence: Cadence) -> tuple[list[HourMinute], timedelta]:
    """One post per equal slot of the window, plus jitter that keeps it in its slot.

    Each post is scheduled at 25% of its slot with jitter of half a slot, so the
    actual time lands uniformly in the middle half of the slot.
    """
    start, length = active_window(cadence)
    slot = length / cadence.posts_per_day
    times = [_at(start + slot * (i + 0.25)) for i in range(cadence.posts_per_day)]
    return times, timedelta(minutes=int(slot / 2))


def engagement_times(cadence: Cadence, tick_minutes: int) -> list[HourMinute]:
    """Every tick_minutes from the window start, strictly inside the window."""
    start, length = active_window(cadence)
    return [_at(start + offset) for offset in range(0, length, tick_minutes)]


def reflection_time(cadence: Cadence) -> HourMinute:
    """Once a day, at the end of the active window."""
    start, length = active_window(cadence)
    return _at(start + length)


def calendars(times: Iterable[HourMinute]) -> list[ScheduleCalendarSpec]:
    """Group (hour, minute) pairs into one calendar entry per distinct minute."""
    hours_by_minute: dict[int, list[int]] = defaultdict(list)
    for hour, minute in times:
        hours_by_minute[minute].append(hour)
    return [
        ScheduleCalendarSpec(
            minute=(ScheduleRange(minute),),
            hour=tuple(ScheduleRange(hour) for hour in sorted(hours)),
        )
        for minute, hours in sorted(hours_by_minute.items())
    ]


# --- Schedules ---


DISABLED_NOTE = "agent schedules disabled (GENAI_SCHEDULES_ENABLED=false)"
ADMIN_PAUSE_NOTE = "paused by the admin"
METRICS_DISABLED_NOTE = (
    "metrics schedule disabled (GENAI_METRICS_SCHEDULE_ENABLED=false)"
)


def build_schedules(
    persona: Persona,
    engagement: EngagementConfig | None = None,
    *,
    enabled: bool = True,
    admin_paused: bool = False,
    entitled: bool = False,
) -> dict[str, Schedule]:
    """The persona's three schedules; paused if the persona is, or if not `enabled`.
    `entitled`: a spawned genial, whose posts the entitlements start (no `post-` schedule)."""
    engagement = engagement or EngagementConfig()
    core = persona.core
    cadence = core.posting_cadence
    note = f"persona status: {core.status}" if enabled else DISABLED_NOTE
    state = ScheduleState(
        paused=core.status == "paused" or not enabled or admin_paused,
        note=ADMIN_PAUSE_NOTE if admin_paused else note,
    )
    post_id, engage_id, reflect_id = schedule_ids(core.handle)
    post_times, jitter = posting_times(cadence)
    # A spawned genial's active hours are LOCAL, from its home city (ADR 0043): Temporal
    # reads the calendars in that zone, so daylight saving is followed. The house genials'
    # cadence stays in UTC.
    zone = home_zone(persona).key if entitled else None

    posts = {
        post_id: Schedule(
            action=ScheduleActionStartWorkflow(
                PostWorkflow.run, core.id, id=post_id, task_queue=TASK_QUEUE
            ),
            spec=ScheduleSpec(calendars=calendars(post_times), jitter=jitter),
            # Runs of one agent never stack and pay twice (owner's order, 2026-12-02): a
            # post run still waiting for review (up to 72h) makes the next tick skip.
            policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP),
            state=state,
        )
    }
    return {
        **({} if entitled else posts),
        engage_id: Schedule(
            action=ScheduleActionStartWorkflow(
                EngagementWorkflow.run,
                args=[core.id, engagement],
                id=engage_id,
                task_queue=TASK_QUEUE,
            ),
            spec=ScheduleSpec(
                calendars=calendars(engagement_times(cadence, engagement.tick_minutes)),
                time_zone_name=zone,
            ),
            policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP),
            state=state,
        ),
        reflect_id: Schedule(
            action=ScheduleActionStartWorkflow(
                ReflectionWorkflow.run, core.id, id=reflect_id, task_queue=TASK_QUEUE
            ),
            spec=ScheduleSpec(
                calendars=calendars([reflection_time(cadence)]), time_zone_name=zone
            ),
            policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP),
            state=state,
        ),
    }


def build_platform_schedules(*, enabled: bool = True) -> dict[str, Schedule]:
    """The schedules that don't belong to a persona. `enabled` is the metrics one's:
    the media sync always runs, as removing media from public view depends on it."""
    return {
        METRICS_SCHEDULE_ID: Schedule(
            action=ScheduleActionStartWorkflow(
                MetricsWorkflow.run, id=METRICS_SCHEDULE_ID, task_queue=TASK_QUEUE
            ),
            spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=METRICS_EVERY)]),
            policy=SchedulePolicy(
                overlap=ScheduleOverlapPolicy.SKIP,
                # A capture counts engagement as of when it runs, so there's no point
                # catching up on those missed while Temporal was down.
                catchup_window=METRICS_EVERY,
            ),
            state=ScheduleState(
                paused=not enabled,
                note="platform metrics" if enabled else METRICS_DISABLED_NOTE,
            ),
        ),
        MEDIA_SYNC_SCHEDULE_ID: Schedule(
            action=ScheduleActionStartWorkflow(
                MediaSyncWorkflow.run, id=MEDIA_SYNC_SCHEDULE_ID, task_queue=TASK_QUEUE
            ),
            spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=MEDIA_SYNC_EVERY)]),
            policy=SchedulePolicy(
                overlap=ScheduleOverlapPolicy.SKIP,
                catchup_window=MEDIA_SYNC_EVERY,
            ),
            state=ScheduleState(note="public media sync"),
        ),
        GENIAL_REQUESTS_SCHEDULE_ID: Schedule(
            action=ScheduleActionStartWorkflow(
                GenialRequestsWorkflow.run,
                id=GENIAL_REQUESTS_SCHEDULE_ID,
                task_queue=TASK_QUEUE,
            ),
            spec=ScheduleSpec(
                intervals=[ScheduleIntervalSpec(every=GENIAL_REQUESTS_EVERY)]
            ),
            policy=SchedulePolicy(
                overlap=ScheduleOverlapPolicy.SKIP,
                catchup_window=GENIAL_REQUESTS_EVERY,
            ),
            state=ScheduleState(note="what owners asked of their genials"),
        ),
        ENTITLED_POSTS_SCHEDULE_ID: Schedule(
            action=ScheduleActionStartWorkflow(
                EntitledPostsWorkflow.run,
                id=ENTITLED_POSTS_SCHEDULE_ID,
                task_queue=TASK_QUEUE,
            ),
            spec=ScheduleSpec(
                intervals=[ScheduleIntervalSpec(every=ENTITLED_POSTS_EVERY)]
            ),
            policy=SchedulePolicy(
                overlap=ScheduleOverlapPolicy.SKIP,
                catchup_window=ENTITLED_POSTS_EVERY,
            ),
            state=ScheduleState(note="posts by entitlements"),
        ),
        SPAWN_DISPATCH_SCHEDULE_ID: Schedule(
            action=ScheduleActionStartWorkflow(
                SpawnDispatchWorkflow.run,
                id=SPAWN_DISPATCH_SCHEDULE_ID,
                task_queue=TASK_QUEUE,
            ),
            spec=ScheduleSpec(
                intervals=[ScheduleIntervalSpec(every=SPAWN_DISPATCH_EVERY)]
            ),
            policy=SchedulePolicy(
                overlap=ScheduleOverlapPolicy.SKIP,
                catchup_window=SPAWN_DISPATCH_EVERY,
            ),
            state=ScheduleState(note="spawn dispatcher"),
        ),
    }


# --- Sync: plan, guard, apply ---

ActionKind = Literal["create", "update", "pause", "unpause", "delete"]
MAX_PRUNE_FRACTION = 0.2


@dataclass(frozen=True)
class SyncAction:
    kind: ActionKind
    schedule_id: str

    def __str__(self) -> str:
        return f"{self.kind:<8} {self.schedule_id}"


@dataclass(frozen=True)
class SyncPlan:
    actions: tuple[SyncAction, ...]
    desired: Mapping[str, Schedule]
    existing: frozenset[str]
    """Persona schedules currently on the server."""
    orphans: frozenset[str]
    """Persona schedules on the server whose persona is gone (deleted only with prune)."""
    persona_count: int

    @property
    def deletes(self) -> tuple[str, ...]:
        return tuple(a.schedule_id for a in self.actions if a.kind == "delete")


class PruneRefused(Exception):
    """Pruning looks dangerous; re-run with force to proceed anyway."""


def check_prune(
    plan: SyncPlan, *, force: bool, max_fraction: float = MAX_PRUNE_FRACTION
) -> None:
    """Refuse to delete when the repository looks empty or too much would go."""
    deletes = plan.deletes
    if not deletes or force:
        return
    if plan.persona_count == 0:
        raise PruneRefused(
            f"the repository returned zero personas; refusing to delete "
            f"{len(deletes)} schedule(s) (use --force)"
        )
    if len(deletes) > max_fraction * len(plan.existing):
        raise PruneRefused(
            f"would delete {len(deletes)} of {len(plan.existing)} schedules "
            f"(more than {max_fraction:.0%}); use --force"
        )


async def _listed_persona_schedules(client: Client) -> set[str]:
    return {
        listed.id
        async for listed in await client.list_schedules()
        if listed.id.startswith(SCHEDULE_PREFIXES)
    }


async def plan_sync(
    client: Client,
    personas: Iterable[Persona],
    *,
    prune: bool = False,
    engagement: EngagementConfig | None = None,
    enabled: bool = True,
    metrics_enabled: bool = True,
    platform: bool = True,
    admin_paused: Collection[UUID] = (),
    entitled: Collection[UUID] = (),
) -> SyncPlan:
    """Compute the changes needed; touches nothing. `entitled`: the spawned genials, which
    get no `post-` schedule (their posts follow their entitlements). With enabled=False every
    persona's schedules are created, updated or paused into the paused state, and
    with metrics_enabled=False the metrics one. With platform=False, only the
    personas' schedules are planned."""
    personas = list(personas)
    desired = build_platform_schedules(enabled=metrics_enabled) if platform else {}
    for persona in personas:
        desired.update(
            build_schedules(
                persona,
                engagement,
                enabled=enabled,
                admin_paused=persona.core.id in admin_paused,
                entitled=persona.core.id in entitled,
            )
        )

    actions: list[SyncAction] = []
    found: set[str] = set()
    for schedule_id, schedule in desired.items():
        try:
            description = await client.get_schedule_handle(schedule_id).describe()
        except RPCError as exc:
            if exc.status != RPCStatusCode.NOT_FOUND:
                raise
            actions.append(SyncAction("create", schedule_id))
            continue
        found.add(schedule_id)
        actions.append(SyncAction("update", schedule_id))
        # Updates don't change the paused state, so it gets its own action.
        if description.schedule.state.paused != schedule.state.paused:
            kind: ActionKind = "pause" if schedule.state.paused else "unpause"
            actions.append(SyncAction(kind, schedule_id))

    found_personas = {i for i in found if i.startswith(SCHEDULE_PREFIXES)}
    existing = frozenset(await _listed_persona_schedules(client) | found_personas)
    orphans = existing - desired.keys()
    if prune:
        actions += [
            SyncAction("delete", schedule_id) for schedule_id in sorted(orphans)
        ]
    return SyncPlan(
        tuple(actions), desired, existing, frozenset(orphans), len(personas)
    )


async def apply_sync(client: Client, plan: SyncPlan) -> None:
    for action in plan.actions:
        handle = client.get_schedule_handle(action.schedule_id)
        match action.kind:
            case "create":
                schedule = plan.desired[action.schedule_id]
                try:
                    await client.create_schedule(action.schedule_id, schedule)
                except ScheduleAlreadyRunningError:  # created since planning
                    await handle.update(_replace_with(schedule))
            case "update":
                await handle.update(_replace_with(plan.desired[action.schedule_id]))
            case "pause":
                await handle.pause(note=plan.desired[action.schedule_id].state.note)
            case "unpause":
                await handle.unpause(note=plan.desired[action.schedule_id].state.note)
            case "delete":
                await _delete_if_present(client, action.schedule_id)


async def sync_persona_schedules(
    client: Client,
    persona: Persona,
    engagement: EngagementConfig | None = None,
    *,
    enabled: bool = True,
    admin_paused: Collection[UUID] = (),
    entitled: bool = False,
) -> SyncPlan:
    """Create or update one persona's schedules and match its paused status."""
    plan = await plan_sync(
        client,
        [persona],
        engagement=engagement,
        enabled=enabled,
        platform=False,
        admin_paused=admin_paused,
        entitled=[persona.core.id] if entitled else (),
    )
    await apply_sync(client, plan)
    return plan


async def sync_all_personas(
    client: Client,
    personas: Iterable[Persona],
    *,
    prune: bool = False,
    force: bool = False,
    engagement: EngagementConfig | None = None,
    enabled: bool = True,
    metrics_enabled: bool = True,
    admin_paused: Collection[UUID] = (),
    entitled: Collection[UUID] = (),
) -> SyncPlan:
    """Sync every persona and the platform schedules; with prune, also delete orphans
    (guarded by check_prune)."""
    plan = await plan_sync(
        client,
        personas,
        prune=prune,
        engagement=engagement,
        enabled=enabled,
        metrics_enabled=metrics_enabled,
        admin_paused=admin_paused,
        entitled=entitled,
    )
    check_prune(plan, force=force)
    await apply_sync(client, plan)
    return plan


def _replace_with(
    schedule: Schedule,
) -> Callable[[ScheduleUpdateInput], ScheduleUpdate]:
    def updater(_: ScheduleUpdateInput) -> ScheduleUpdate:
        return ScheduleUpdate(schedule=schedule)

    return updater


async def _delete_if_present(client: Client, schedule_id: str) -> None:
    try:
        await client.get_schedule_handle(schedule_id).delete()
    except RPCError as exc:
        if exc.status != RPCStatusCode.NOT_FOUND:
            raise


async def delete_persona_schedules(client: Client, handle: str) -> None:
    """Delete one persona's schedules; missing ones are ignored."""
    for schedule_id in schedule_ids(handle):
        await _delete_if_present(client, schedule_id)

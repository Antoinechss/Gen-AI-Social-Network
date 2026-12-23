"""Schedules: pure time computations, then sync/pause/delete on a local dev server.

The time-skipping test server does not implement Schedules, so the server tests use
WorkflowEnvironment.start_local() (Temporal CLI dev server, downloaded on first use).
"""

from datetime import timedelta

import pytest
from temporalio.client import (
    Client,
    ScheduleActionStartWorkflow,
    ScheduleOverlapPolicy,
)

from genai_social.admin.signals import TemporalScheduleSwitch
from genai_social.agents.schemas.loop import EngagementConfig
from genai_social.agents.schemas.persona import Cadence
from genai_social.agents.workflows.schedules import (
    ADMIN_PAUSE_NOTE,
    DISABLED_NOTE,
    ENTITLED_POSTS_SCHEDULE_ID,
    GENIAL_REQUESTS_SCHEDULE_ID,
    MEDIA_SYNC_SCHEDULE_ID,
    METRICS_DISABLED_NOTE,
    METRICS_SCHEDULE_ID,
    SCHEDULE_PREFIXES,
    SPAWN_DISPATCH_SCHEDULE_ID,
    build_platform_schedules,
    build_schedules,
    calendars,
    engagement_times,
    posting_times,
    reflection_time,
    schedule_ids,
    sync_all_personas,
    sync_persona_schedules,
)
from tests.helpers import on_dev_server, paused_states, persona_with


def cadence(window: tuple[int, int], posts: int = 3) -> Cadence:
    return Cadence(posts_per_day=posts, active_hours_utc=window)


# --- Pure time computations ---


def test_posting_times_normal_window() -> None:
    times, jitter = posting_times(cadence((8, 20), posts=3))
    assert times == [(9, 0), (13, 0), (17, 0)]  # 4h slots, 25% into each
    assert jitter == timedelta(hours=2)  # lands in the middle half of each slot


def test_posting_times_overnight_window() -> None:
    times, jitter = posting_times(cadence((22, 4), posts=3))
    assert times == [(22, 30), (0, 30), (2, 30)]
    assert jitter == timedelta(hours=1)


def test_posting_times_whole_day_when_start_equals_end() -> None:
    times, _ = posting_times(cadence((6, 6), posts=4))
    assert times == [(7, 30), (13, 30), (19, 30), (1, 30)]


def test_engagement_times_stay_inside_window() -> None:
    normal = engagement_times(cadence((8, 20)), tick_minutes=20)
    assert len(normal) == 36
    assert normal[0] == (8, 0) and normal[-1] == (19, 40)

    overnight = engagement_times(cadence((22, 4)), tick_minutes=20)
    assert len(overnight) == 18
    assert overnight[0] == (22, 0) and overnight[-1] == (3, 40)
    assert {hour for hour, _ in overnight} == {22, 23, 0, 1, 2, 3}


def test_engagement_ticks_longer_than_an_hour() -> None:
    times = engagement_times(cadence((8, 20)), tick_minutes=90)
    assert times == [
        (8, 0),
        (9, 30),
        (11, 0),
        (12, 30),
        (14, 0),
        (15, 30),
        (17, 0),
        (18, 30),
    ]
    grouped = calendars(times)
    assert [(c.minute[0].start, [h.start for h in c.hour]) for c in grouped] == [
        (0, [8, 11, 14, 17]),
        (30, [9, 12, 15, 18]),
    ]


@pytest.mark.parametrize(
    ("window", "expected"), [((8, 20), (20, 0)), ((22, 4), (4, 0)), ((0, 0), (0, 0))]
)
def test_reflection_runs_at_end_of_window(
    window: tuple[int, int], expected: tuple[int, int]
) -> None:
    assert reflection_time(cadence(window)) == expected


def test_build_schedules_ids_actions_and_overlap() -> None:
    persona = persona_with()
    schedules = build_schedules(persona, EngagementConfig(tick_minutes=30))

    post, engage, reflect = (schedules[i] for i in schedule_ids("nova_chef"))
    for schedule in (post, engage, reflect):  # never stack, never pay twice
        assert schedule.policy.overlap == ScheduleOverlapPolicy.SKIP
    assert engage.policy.overlap == ScheduleOverlapPolicy.SKIP
    assert reflect.policy.overlap == ScheduleOverlapPolicy.SKIP
    assert post.spec.jitter == timedelta(hours=2)
    assert engage.spec.jitter is None

    actions = [s.action for s in (post, engage, reflect)]
    assert all(isinstance(a, ScheduleActionStartWorkflow) for a in actions)
    post_action, engage_action, reflect_action = (
        a for a in actions if isinstance(a, ScheduleActionStartWorkflow)
    )
    assert (post_action.workflow, engage_action.workflow, reflect_action.workflow) == (
        "PostWorkflow",
        "EngagementWorkflow",
        "ReflectionWorkflow",
    )
    assert post_action.task_queue == "agents"
    assert engage_action.args == [persona.core.id, EngagementConfig(tick_minutes=30)]
    assert not any(s.state.paused for s in schedules.values())


def test_paused_persona_builds_paused_schedules() -> None:
    schedules = build_schedules(persona_with(status="paused"))
    assert all(s.state.paused for s in schedules.values())


def test_disabled_schedules_are_paused_even_for_active_personas() -> None:
    schedules = build_schedules(persona_with(), enabled=False)
    assert all(s.state.paused for s in schedules.values())
    assert {s.state.note for s in schedules.values()} == {DISABLED_NOTE}


def test_metrics_are_captured_every_15_minutes_without_overlap() -> None:
    schedule_id = METRICS_SCHEDULE_ID
    schedule = build_platform_schedules()[schedule_id]
    assert not schedule_id.startswith(SCHEDULE_PREFIXES)  # so it's never pruned
    [interval] = schedule.spec.intervals
    assert interval.every == timedelta(minutes=15)
    assert schedule.policy.overlap == ScheduleOverlapPolicy.SKIP
    assert schedule.policy.catchup_window == timedelta(minutes=15)
    assert isinstance(schedule.action, ScheduleActionStartWorkflow)
    assert schedule.action.workflow == "MetricsWorkflow"
    assert schedule.action.task_queue == "agents"
    assert not schedule.state.paused

    disabled = build_platform_schedules(enabled=False)[METRICS_SCHEDULE_ID]
    assert (disabled.state.paused, disabled.state.note) == (True, METRICS_DISABLED_NOTE)


def test_public_media_is_synced_every_5_minutes_even_with_metrics_off() -> None:
    schedules = build_platform_schedules(enabled=False)
    assert set(schedules) == {
        METRICS_SCHEDULE_ID,
        MEDIA_SYNC_SCHEDULE_ID,
        ENTITLED_POSTS_SCHEDULE_ID,
        SPAWN_DISPATCH_SCHEDULE_ID,
        GENIAL_REQUESTS_SCHEDULE_ID,
    }
    schedule = schedules[MEDIA_SYNC_SCHEDULE_ID]
    assert not MEDIA_SYNC_SCHEDULE_ID.startswith(SCHEDULE_PREFIXES)  # never pruned
    [interval] = schedule.spec.intervals
    assert interval.every == timedelta(minutes=5)
    assert schedule.policy.overlap == ScheduleOverlapPolicy.SKIP
    assert isinstance(schedule.action, ScheduleActionStartWorkflow)
    assert schedule.action.workflow == "MediaSyncWorkflow"
    assert not schedule.state.paused


# --- Dev server ---


def test_sync_creates_then_updates_schedules() -> None:
    async def scenario(client: Client) -> None:
        await sync_persona_schedules(client, persona_with(posts=3))
        post_id, engage_id, reflect_id = schedule_ids("nova_chef")

        post = await client.get_schedule_handle(post_id).describe()
        assert (
            len(post.schedule.spec.calendars) == 1
        )  # 9:00, 13:00, 17:00 share minute 0
        assert [h.start for h in post.schedule.spec.calendars[0].hour] == [9, 13, 17]
        assert post.schedule.policy.overlap == ScheduleOverlapPolicy.SKIP

        engage = await client.get_schedule_handle(engage_id).describe()
        assert engage.schedule.policy.overlap == ScheduleOverlapPolicy.SKIP
        for when in engage.info.next_action_times:
            assert 8 <= when.hour < 20  # only inside the active window

        reflect = await client.get_schedule_handle(reflect_id).describe()
        assert all(
            (t.hour, t.minute) == (20, 0) for t in reflect.info.next_action_times
        )

        # Second sync with a new cadence updates instead of failing.
        await sync_persona_schedules(client, persona_with(posts=2, window=(22, 4)))
        post = await client.get_schedule_handle(post_id).describe()
        # 3h slots from 22:00: posts at 22:45 and 01:45
        assert [c.minute[0].start for c in post.schedule.spec.calendars] == [45]
        assert [h.start for h in post.schedule.spec.calendars[0].hour] == [1, 22]

    on_dev_server(scenario)


def test_paused_status_pauses_and_resumes_all_three() -> None:
    async def scenario(client: Client) -> None:
        await sync_persona_schedules(client, persona_with())
        assert await paused_states(client, "nova_chef") == [False] * 3

        await sync_persona_schedules(client, persona_with(status="paused"))
        assert await paused_states(client, "nova_chef") == [True] * 3

        await sync_persona_schedules(client, persona_with(status="active"))
        assert await paused_states(client, "nova_chef") == [False] * 3

    on_dev_server(scenario)


def test_syncing_everyone_also_syncs_the_metrics_schedule() -> None:
    async def scenario(client: Client) -> None:
        handle = client.get_schedule_handle(METRICS_SCHEDULE_ID)

        await sync_persona_schedules(client, persona_with())  # only that persona's
        listed = {s.id async for s in await client.list_schedules()}
        assert METRICS_SCHEDULE_ID not in listed

        await sync_all_personas(client, [persona_with()])
        described = await handle.describe()
        [interval] = described.schedule.spec.intervals
        assert interval.every == timedelta(minutes=15)
        assert described.schedule.policy.overlap == ScheduleOverlapPolicy.SKIP
        first, second = described.info.next_action_times[:2]
        assert second - first == timedelta(minutes=15)

        for enabled in (True, False):  # each setting only affects its own schedules
            for metrics_enabled in (True, False):
                await sync_all_personas(
                    client,
                    [persona_with()],
                    enabled=enabled,
                    metrics_enabled=metrics_enabled,
                )
                paused = (await handle.describe()).schedule.state.paused
                assert paused is not metrics_enabled
                assert await paused_states(client, "nova_chef") == [not enabled] * 3

    on_dev_server(scenario)


def test_a_pause_by_the_admin_survives_a_sync_until_it_is_lifted() -> None:
    async def scenario(client: Client) -> None:
        persona = persona_with()
        await sync_persona_schedules(client, persona)
        paused = {persona.core.id}
        for _ in range(2):  # a sync never undoes it
            await sync_persona_schedules(client, persona, admin_paused=paused)
            assert await paused_states(client, "nova_chef") == [True] * 3
        post_id = schedule_ids("nova_chef")[0]
        found = await client.get_schedule_handle(post_id).describe()
        assert found.schedule.state.note == ADMIN_PAUSE_NOTE
        await sync_persona_schedules(client, persona)
        assert await paused_states(client, "nova_chef") == [False] * 3

    on_dev_server(scenario)


def test_the_admin_switch_pauses_and_resumes_only_what_may_run() -> None:
    async def scenario(client: Client) -> None:
        async def connected() -> Client:
            return client

        switch = TemporalScheduleSwitch(connected, schedules_enabled=True)
        await switch.pause("nova_chef")  # not created yet: nothing to do
        await sync_persona_schedules(client, persona_with())
        await switch.pause("nova_chef")
        assert await paused_states(client, "nova_chef") == [True] * 3
        await switch.resume("nova_chef", "paused")  # its persona says paused
        await TemporalScheduleSwitch(connected, schedules_enabled=False).resume(
            "nova_chef", "active"
        )
        assert await paused_states(client, "nova_chef") == [True] * 3
        await switch.resume("nova_chef", "active")
        assert await paused_states(client, "nova_chef") == [False] * 3

    on_dev_server(scenario)


def test_the_spawn_dispatcher_runs_every_10_seconds_and_is_never_pruned() -> None:
    schedule = build_platform_schedules(enabled=False)[SPAWN_DISPATCH_SCHEDULE_ID]
    assert not SPAWN_DISPATCH_SCHEDULE_ID.startswith(SCHEDULE_PREFIXES)
    [interval] = schedule.spec.intervals
    assert interval.every == timedelta(seconds=10)
    assert schedule.policy.overlap == ScheduleOverlapPolicy.SKIP
    assert isinstance(schedule.action, ScheduleActionStartWorkflow)
    assert schedule.action.workflow == "SpawnDispatchWorkflow"
    # Always on: the `spawns` switch in the database decides whether it does anything.
    assert not schedule.state.paused


def test_owners_requests_are_carried_out_every_minute_whatever_the_switches() -> None:
    schedule = build_platform_schedules(enabled=False)[GENIAL_REQUESTS_SCHEDULE_ID]
    assert not GENIAL_REQUESTS_SCHEDULE_ID.startswith(SCHEDULE_PREFIXES)  # never pruned
    [interval] = schedule.spec.intervals
    assert interval.every == timedelta(minutes=1)
    assert schedule.policy.overlap == ScheduleOverlapPolicy.SKIP
    assert isinstance(schedule.action, ScheduleActionStartWorkflow)
    assert schedule.action.workflow == "GenialRequestsWorkflow"
    assert not schedule.state.paused

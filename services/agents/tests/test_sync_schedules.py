"""Schedule sync safety: dry run by default, prune only on request, prune guards."""

import pytest
from temporalio.client import Client
from temporalio.service import RPCError, RPCStatusCode

from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.schedules import (
    DISABLED_NOTE,
    ENTITLED_POSTS_SCHEDULE_ID,
    GENIAL_REQUESTS_SCHEDULE_ID,
    MEDIA_SYNC_SCHEDULE_ID,
    METRICS_DISABLED_NOTE,
    METRICS_SCHEDULE_ID,
    SPAWN_DISPATCH_SCHEDULE_ID,
    PruneRefused,
    SyncAction,
    SyncPlan,
    check_prune,
    schedule_ids,
)
from genai_social.agents.workflows.sync_schedules import EXIT_REFUSED, run
from tests.helpers import on_dev_server, paused_states, persona_with, wait_listed

FIVE = [persona_with(f"persona_{i}") for i in range(5)]  # 15 schedules


def plan_with(deletes: int, existing: int, personas: int) -> SyncPlan:
    ids = [f"post-p{i}" for i in range(existing)]
    return SyncPlan(
        actions=tuple(SyncAction("delete", i) for i in ids[:deletes]),
        desired={},
        existing=frozenset(ids),
        orphans=frozenset(ids[:deletes]),
        persona_count=personas,
    )


async def cli(
    client: Client,
    personas: list[Persona],
    *argv: str,
    enabled: bool = True,
    metrics_enabled: bool = True,
) -> tuple[int, list[str]]:
    lines: list[str] = []
    code = await run(
        client,
        personas,
        argv,
        out=lines.append,
        enabled=enabled,
        metrics_enabled=metrics_enabled,
    )
    return code, lines


PLATFORM_IDS = (
    METRICS_SCHEDULE_ID,
    MEDIA_SYNC_SCHEDULE_ID,
    GENIAL_REQUESTS_SCHEDULE_ID,
    ENTITLED_POSTS_SCHEDULE_ID,
    SPAWN_DISPATCH_SCHEDULE_ID,
)
P = len(PLATFORM_IDS)


async def metrics_paused(client: Client) -> bool:
    handle = client.get_schedule_handle(METRICS_SCHEDULE_ID)
    return (await handle.describe()).schedule.state.paused


async def exists(client: Client, schedule_id: str) -> bool:
    try:
        await client.get_schedule_handle(schedule_id).describe()
    except RPCError as exc:
        if exc.status == RPCStatusCode.NOT_FOUND:
            return False
        raise
    return True


async def apply_all(client: Client, personas: list[Persona]) -> None:
    code, _ = await cli(client, personas, "--apply")
    assert code == 0
    await wait_listed(
        client, {i for p in personas for i in schedule_ids(p.core.handle)}
    )


# --- Guards (pure) ---


def test_guard_allows_plans_without_deletes_even_with_zero_personas() -> None:
    check_prune(plan_with(deletes=0, existing=15, personas=0), force=False)


def test_guard_refuses_prune_when_repository_returns_zero_personas() -> None:
    plan = plan_with(deletes=3, existing=3, personas=0)
    with pytest.raises(PruneRefused, match="zero personas"):
        check_prune(plan, force=False)
    check_prune(plan, force=True)


def test_guard_allows_up_to_20_percent() -> None:
    check_prune(plan_with(deletes=3, existing=15, personas=4), force=False)


def test_guard_refuses_more_than_20_percent_unless_forced() -> None:
    plan = plan_with(deletes=4, existing=15, personas=4)
    with pytest.raises(PruneRefused, match="would delete 4 of 15 schedules"):
        check_prune(plan, force=False)
    check_prune(plan, force=True)


# --- CLI on a dev server ---


def test_dry_run_is_the_default_and_changes_nothing() -> None:
    async def scenario(client: Client) -> None:
        persona = persona_with("dry_one")
        code, lines = await cli(client, [persona])

        assert code == 0
        ids = (*PLATFORM_IDS, *schedule_ids("dry_one"))
        assert lines == [
            *(f"create   {i}" for i in ids),
            "dry run: 8 change(s) planned; re-run with --apply",
        ]
        assert not any([await exists(client, i) for i in ids])

    on_dev_server(scenario)


def test_dry_run_reports_updates_and_pauses_then_apply_executes_them() -> None:
    async def scenario(client: Client) -> None:
        await apply_all(client, [persona_with("pausing")])
        paused = persona_with("pausing", status="paused")

        code, lines = await cli(client, [paused])
        assert code == 0
        assert lines[:P] == [f"update   {i}" for i in PLATFORM_IDS]  # no persona's
        assert [line.split()[0] for line in lines[P:-1]] == ["update", "pause"] * 3
        assert await paused_states(client, "pausing") == [False] * 3  # dry run

        assert (await cli(client, [paused], "--apply"))[0] == 0
        assert await paused_states(client, "pausing") == [True] * 3

    on_dev_server(scenario)


def test_orphans_kept_without_prune_and_deleted_with_prune() -> None:
    async def scenario(client: Client) -> None:
        await apply_all(client, FIVE)
        remaining, gone = FIVE[:4], FIVE[4].core.handle

        code, lines = await cli(client, remaining, "--apply")
        assert code == 0
        assert "kept 3 orphaned schedule(s); pass --prune to delete them" in lines
        assert all([await exists(client, i) for i in schedule_ids(gone)])

        code, lines = await cli(client, remaining, "--prune", "--apply")  # 3/15 = 20%
        assert code == 0
        assert {f"delete   {i}" for i in schedule_ids(gone)} <= set(lines)
        assert not any([await exists(client, i) for i in schedule_ids(gone)])

    on_dev_server(scenario)


def test_prune_over_20_percent_refused_unless_forced() -> None:
    async def scenario(client: Client) -> None:
        await apply_all(client, FIVE)
        remaining = FIVE[:3]
        gone_ids = [i for p in FIVE[3:] for i in schedule_ids(p.core.handle)]

        code, lines = await cli(client, remaining, "--prune", "--apply")  # 6/15 = 40%
        assert code == EXIT_REFUSED
        assert lines[-1].startswith("refused: would delete 6 of 15 schedules")
        assert all([await exists(client, i) for i in gone_ids])

        code, _ = await cli(client, remaining, "--prune", "--apply", "--force")
        assert code == 0
        assert not any([await exists(client, i) for i in gone_ids])

    on_dev_server(scenario)


def test_prune_with_zero_personas_refused_unless_forced() -> None:
    async def scenario(client: Client) -> None:
        await apply_all(client, [persona_with("lonely")])

        code, lines = await cli(client, [], "--prune", "--apply")
        assert code == EXIT_REFUSED
        assert "zero personas" in lines[-1]
        assert all([await exists(client, i) for i in schedule_ids("lonely")])

        code, _ = await cli(client, [], "--prune", "--apply", "--force")
        assert code == 0
        assert not any([await exists(client, i) for i in schedule_ids("lonely")])
        assert await exists(client, METRICS_SCHEDULE_ID)  # never pruned

    on_dev_server(scenario)


def test_disabled_schedules_are_created_paused_and_resume_once_enabled() -> None:
    async def scenario(client: Client) -> None:
        persona = persona_with("switch")
        ids = schedule_ids("switch")

        code, lines = await cli(client, [persona], "--apply", enabled=False)
        assert code == 0
        assert lines[0].startswith(f"{DISABLED_NOTE}: they are created")
        assert await paused_states(client, "switch") == [True] * 3
        assert not await metrics_paused(client)  # runs on its own
        described = [await client.get_schedule_handle(i).describe() for i in ids]
        assert {d.schedule.state.note for d in described} == {DISABLED_NOTE}

        code, lines = await cli(client, [persona], "--apply")  # enabled
        assert code == 0
        assert lines[:P] == [f"update   {i}" for i in PLATFORM_IDS]
        assert [line.split()[0] for line in lines[P:-1]] == ["update", "unpause"] * 3
        assert await paused_states(client, "switch") == [False] * 3

        code, lines = await cli(client, [persona], "--apply", enabled=False)
        assert lines[1 : P + 1] == [f"update   {i}" for i in PLATFORM_IDS]
        assert [line.split()[0] for line in lines[P + 1 : -1]] == [
            "update",
            "pause",
        ] * 3
        assert await paused_states(client, "switch") == [True] * 3
        assert not await metrics_paused(client)

    on_dev_server(scenario)


def test_the_metrics_schedule_has_its_own_switch() -> None:
    async def scenario(client: Client) -> None:
        persona = persona_with("switch")
        code, lines = await cli(client, [persona], "--apply", metrics_enabled=False)
        assert code == 0
        assert lines[0].startswith(METRICS_DISABLED_NOTE)
        assert await metrics_paused(client)
        assert await paused_states(client, "switch") == [False] * 3

        code, lines = await cli(client, [persona], "--apply")
        assert code == 0
        assert f"unpause  {METRICS_SCHEDULE_ID}" in lines
        assert not await metrics_paused(client)

    on_dev_server(scenario)

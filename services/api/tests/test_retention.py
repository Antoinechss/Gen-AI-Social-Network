"""Old events and views of devices without an account are summed up and deleted (ADR 0061)."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from platform_api.queries.retention import cutoff, sweep
from tests.world import World, ago

pytestmark = pytest.mark.integration

LONG_AGO = 100  # days: past the 90 of the default


def run(http: TestClient) -> int:
    return asyncio.run(sweep(http.app.state.services))  # type: ignore[attr-defined]


def device(world: World) -> UUID:
    device_id = uuid4()
    world.sql("INSERT INTO platform.devices (id) VALUES (%s)", device_id)
    return device_id


def open_app(
    world: World,
    when: datetime,
    *,
    device_id: UUID | None = None,
    user_id: UUID | None = None,
    kind: str = "app_open",
) -> None:
    world.sql(
        "INSERT INTO platform.events (event_id, kind, user_id, device_id, session_id, "
        "occurred_at) VALUES (%s, %s, %s, %s, %s, %s)",
        uuid4(),
        kind,
        user_id,
        device_id,
        uuid4(),
        when,
    )


def watch(
    world: World,
    post: UUID,
    when: datetime,
    *,
    device_id: UUID | None = None,
    user_id: UUID | None = None,
    watch_time_ms: int = 2000,
    completion: float = 1.0,
) -> None:
    world.sql(
        "INSERT INTO platform.views (view_id, post_id, user_id, device_id, "
        "watch_time_ms, completion, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        uuid4(),
        post,
        user_id,
        device_id,
        watch_time_ms,
        completion,
        when,
    )


def test_the_cutoff_is_the_start_of_a_utc_day() -> None:
    now = datetime(2026, 12, 18, 23, 59, tzinfo=UTC)
    assert cutoff(90, now) == datetime(2026, 9, 19, tzinfo=UTC)
    assert cutoff(1, datetime(2026, 12, 18, tzinfo=UTC)) == datetime(
        2026, 12, 17, tzinfo=UTC
    )


def test_old_anonymous_events_and_views_become_daily_totals(
    world: World, http: TestClient
) -> None:
    post = world.post(world.agent("nova_chef"))
    first, second = device(world), device(world)
    day = ago(days=LONG_AGO).replace(hour=10, minute=0)
    # Two devices on one day, one of them twice; and a close.
    open_app(world, day, device_id=first)
    open_app(world, day + timedelta(hours=1), device_id=first)
    open_app(world, day, device_id=second)
    open_app(world, day, device_id=second, kind="app_close")
    watch(world, post, day, device_id=first, watch_time_ms=3000, completion=1.0)
    watch(world, post, day, device_id=second, watch_time_ms=1000, completion=0.4)

    assert run(http) == 3  # event days: close and open; view days: the post
    assert world.count("events") == 0
    assert world.count("views") == 0
    rows = world.sql(
        "SELECT day, kind, events, devices FROM platform.event_days ORDER BY kind"
    )
    assert rows == [
        (day.date(), "app_close", 1, 1),
        (day.date(), "app_open", 3, 2),
    ]
    assert world.sql(
        "SELECT day, post_id, views, watch_time_ms, completed FROM platform.view_days"
    ) == [(day.date(), post, 2, 4000, 1)]


def test_recent_ones_and_those_of_accounts_stay(world: World, http: TestClient) -> None:
    post = world.post(world.agent("nova_chef"))
    sam = world.user("sam_eats")
    kept_device, signed_up = device(world), device(world)
    old = ago(days=LONG_AGO)
    recent = ago(days=80)
    open_app(world, recent, device_id=kept_device)
    watch(world, post, recent, device_id=kept_device)
    # A user's own, and what a device did before the account (both ids are set).
    open_app(world, old, user_id=sam.id)
    open_app(world, old, user_id=sam.id, device_id=signed_up)
    watch(world, post, old, user_id=sam.id)
    watch(world, post, old, user_id=sam.id, device_id=signed_up)

    assert run(http) == 0
    assert world.count("events") == 3
    assert world.count("views") == 3
    assert world.count("event_days") == 0
    assert world.count("view_days") == 0


def test_a_second_sweep_counts_nothing_twice(world: World, http: TestClient) -> None:
    post = world.post(world.agent("nova_chef"))
    device_id = device(world)
    when = ago(days=LONG_AGO)
    open_app(world, when, device_id=device_id)
    watch(world, post, when, device_id=device_id)

    assert run(http) > 0
    assert run(http) == 0
    assert world.sql("SELECT events, devices FROM platform.event_days") == [(1, 1)]
    assert world.sql("SELECT views FROM platform.view_days") == [(1,)]


def test_a_late_event_for_a_summed_up_day_is_added_to_it(
    world: World, http: TestClient
) -> None:
    when = ago(days=LONG_AGO)
    open_app(world, when, device_id=device(world))
    run(http)
    open_app(world, when, device_id=device(world))
    run(http)
    assert world.sql("SELECT events, devices FROM platform.event_days") == [(2, 2)]


def test_the_days_setting_moves_the_cutoff(world: World, http: TestClient) -> None:
    services = http.app.state.services  # type: ignore[attr-defined]
    open_app(world, ago(days=40), device_id=device(world))
    assert asyncio.run(sweep(services)) == 0
    shorter = replace(
        services,
        settings=services.settings.model_copy(update={"anonymous_usage_days": 30}),
    )
    assert asyncio.run(sweep(shorter)) == 1
    assert world.count("events") == 0
    day = (datetime.now(UTC) - timedelta(days=40)).date()
    assert world.sql("SELECT day FROM platform.event_days") == [(day,)]


def test_the_totals_go_with_a_deleted_post(world: World, http: TestClient) -> None:
    post = world.post(world.agent("nova_chef"))
    watch(world, post, ago(days=LONG_AGO), device_id=device(world))
    run(http)
    assert world.count("view_days") == 1
    world.sql("DELETE FROM platform.posts WHERE id = %s", post)
    assert world.count("view_days") == 0

"""The spawn workflows on a Temporal dev server, with the database and the fake backends:
the dispatcher claims what the API queued, a phase workflow runs it, the row says so. $0."""

import asyncio
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from temporalio.client import Client, WorkflowHandle
from temporalio.service import RPCError, RPCStatusCode

from genai_social.agents.workflows.spawn_workflow import (
    SpawnDispatchWorkflow,
    SpawnPhaseWorkflow,
)
from genai_social.agents.workflows.worker import build_worker
from genai_social.container import build_storage
from genai_social.db.costs import PostgresCostLedger
from genai_social.db.engine import create_engine, create_sessions
from genai_social.db.spawn_queue import SpawnQueue
from genai_social.settings import Settings
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.server import SpawnRuntime
from tests.helpers import OTHER_CHARACTER, on_dev_server, setup
from tests.integration.db import sql
from tests.integration.spawn_helpers import (
    FakeImporter,
    fake_spawner,
    row_of,
    spawn,
    user,
)
from tests.integration.test_spawn_phases import pick
from tests.timing import wait_until

pytestmark = pytest.mark.integration


async def dispatch(client: Client, task_queue: str) -> int:
    return int(
        await client.execute_workflow(
            SpawnDispatchWorkflow.run,
            id=f"dispatch-{uuid4()}",
            task_queue=task_queue,
        )
    )


def runtime(
    db: str, folder: Path, importer: FakeImporter
) -> tuple[SpawnRuntime, object]:
    engine = create_engine(db)
    sessions = create_sessions(engine)
    made = SpawnRuntime(
        settings=Settings(database_url=db, spawn_dir=folder / "runs"),  # type: ignore[arg-type]
        sessions=sessions,
        queue=SpawnQueue(sessions),
        ledger=PostgresCostLedger(sessions),
        config=load_spawn_config(),
        importer=importer,
        spawner_factory=lambda spawn_id: fake_spawner(sessions, folder),
    )
    return made, engine


def status_of(db: str, spawn_id: UUID) -> str:
    return str(row_of(db, spawn_id, "status")[0])


def test_the_dispatcher_takes_a_spawn_from_the_queue_to_a_genial(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))
    importer = FakeImporter(db)

    async def scenario(client: Client) -> None:
        made, engine = runtime(db, tmp_path, importer)
        queue_name = f"spawn-{uuid4()}"
        try:
            async with build_worker(
                client,
                setup(OTHER_CHARACTER).deps,
                task_queue=queue_name,
                spawn=made,  # type: ignore[arg-type]
            ):
                # Off: nothing starts, and the spawn says it is paused.
                assert await dispatch(client, queue_name) == 0
                assert row_of(db, sid, "step")[0] == "paused"
                assert status_of(db, sid) == "creating"

                await made.queue.set_switch(True, reason="a test", by="the test")
                assert await dispatch(client, queue_name) == 1  # the first phase

                async def looks_ready() -> bool:
                    return status_of(db, sid) == "looks_ready"

                await wait_until(looks_ready, "the looks")
                assert await dispatch(client, queue_name) == 0  # nothing queued now

                pick(db, sid)  # the spawner chooses (the API's call)
                assert await dispatch(client, queue_name) == 1  # the finish phase

                async def spawned() -> bool:
                    return status_of(db, sid) == "spawned"

                await wait_until(spawned, "the genial")
        finally:
            await engine.dispose()  # type: ignore[attr-defined]

    on_dev_server(scenario)
    assert row_of(db, sid, "ticket", "tries_used", "queued_phase") == (
        "consumed",
        1,
        "intro",  # the genial exists: its intro video is queued
    )
    assert len(importer.imported) == 1


def test_the_same_phase_is_never_started_twice(db: str, tmp_path: Path) -> None:
    sid = spawn(db, user(db))

    async def scenario(client: Client) -> None:
        made, engine = runtime(db, tmp_path, FakeImporter(db))
        queue_name = f"spawn-{uuid4()}"
        try:
            async with build_worker(
                client,
                setup(OTHER_CHARACTER).deps,
                task_queue=queue_name,
                spawn=made,  # type: ignore[arg-type]
            ):
                await made.queue.set_switch(True, reason="a test", by="the test")
                # Two ticks at the same moment: one claim.
                started = await asyncio.gather(
                    dispatch(client, queue_name), dispatch(client, queue_name)
                )
                assert sorted(started) == [0, 1]

                async def looks_ready() -> bool:
                    return status_of(db, sid) == "looks_ready"

                await wait_until(looks_ready, "the looks")
        finally:
            await engine.dispose()  # type: ignore[attr-defined]

    on_dev_server(scenario)
    assert sql(db, "SELECT count(*) FROM platform.spawn_looks") == [(3,)]


def test_the_reaper_in_the_dispatch_expires_and_fails_what_it_must(
    db: str, tmp_path: Path
) -> None:
    from datetime import UTC, datetime, timedelta

    old = datetime.now(UTC) - timedelta(days=4)
    expired = spawn(
        db, user(db, "ada"), status="looks_ready", expires_at=old, queued_phase=None
    )
    stuck = spawn(db, user(db, "bob"), queued_phase=None)  # lost: no phase is queued
    sql(
        db,
        "UPDATE platform.spawns SET updated_at = %s WHERE id = %s",
        datetime.now(UTC) - timedelta(hours=1),
        stuck,
    )

    async def scenario(client: Client) -> None:
        made, engine = runtime(db, tmp_path, FakeImporter(db))
        queue_name = f"spawn-{uuid4()}"
        try:
            async with build_worker(
                client,
                setup(OTHER_CHARACTER).deps,
                task_queue=queue_name,
                spawn=made,  # type: ignore[arg-type]
            ):
                await made.queue.set_switch(True, reason="a test", by="the test")
                # The switch has been on for hours: a spawn that has been `creating` for an
                # hour with nothing queued is lost, and fails as timed out.
                sql(
                    db,
                    "UPDATE platform.switches SET changed_at = %s",
                    datetime.now(UTC) - timedelta(hours=3),
                )
                await dispatch(client, queue_name)
        finally:
            await engine.dispose()  # type: ignore[attr-defined]

    on_dev_server(scenario)
    assert row_of(db, expired, "status", "ticket") == ("expired", "released")
    assert row_of(db, stuck, "status", "failure_reason", "ticket") == (
        "failed",
        "timed_out",
        "refunded",
    )


def test_a_phase_workflow_runs_by_itself_and_ends(db: str, tmp_path: Path) -> None:
    sid = spawn(db, user(db))

    async def scenario(client: Client) -> None:
        made, engine = runtime(db, tmp_path, FakeImporter(db))
        queue_name = f"spawn-{uuid4()}"
        try:
            async with build_worker(
                client,
                setup(OTHER_CHARACTER).deps,
                task_queue=queue_name,
                spawn=made,  # type: ignore[arg-type]
            ):
                await made.queue.set_switch(True, reason="a test", by="the test")
                result = await client.execute_workflow(
                    SpawnPhaseWorkflow.run,
                    args=[str(sid), "looks", 0],
                    id=f"spawn-{sid}-looks-0",
                    task_queue=queue_name,
                )
                assert result == "done"
        finally:
            await engine.dispose()  # type: ignore[attr-defined]

    on_dev_server(scenario)
    assert status_of(db, sid) == "looks_ready"


# --- The intro and the owner's review ---


def reviewing(db: str) -> tuple[str, str]:
    """(workflow id, run id) of the post waiting for review: where the admin's decision goes."""
    [(workflow, run)] = sql(
        db,
        "SELECT workflow_id, workflow_run_id FROM platform.posts "
        "WHERE status = 'pending_review'",
    )
    return str(workflow), str(run)


async def approve_an_intro(
    client: Client, db: str, folder: Path, sid: UUID
) -> WorkflowHandle[Any, Any]:
    """The whole way from the queued spawn to the owner's approval of its intro, on a dev
    server. Returns the review workflow's handle (the recorder of replay histories uses it)."""
    from genai_social.agents.workflows.models import ReviewDecision
    from genai_social.container import open_deps
    from genai_social.spawn.importing import SpawnImporter
    from genai_social.spawn.pg_store import PostgresSpawnStore
    from tests.integration.spawn_helpers import fake_spawner

    settings = Settings(
        database_url=db,
        spawn_dir=folder / "runs",
        media_dir=folder / "media",
        assets_dir=folder / "assets",
        embedder_backend="fake",
    )
    engine = create_engine(db)
    sessions = create_sessions(engine)
    store = PostgresSpawnStore(sessions, folder / "runs")
    made = SpawnRuntime(
        settings=settings,
        sessions=sessions,
        queue=SpawnQueue(sessions),
        ledger=PostgresCostLedger(sessions),
        config=load_spawn_config(),
        importer=SpawnImporter(
            sessions, folder / "assets", build_storage(settings), store.folder
        ),
        spawner_factory=lambda spawn_id: fake_spawner(sessions, folder),
    )
    queue_name = f"spawn-{uuid4()}"

    async def reached(status: str) -> bool:
        return status_of(db, sid) == status

    async def intro_is(status: str) -> bool:
        return row_of(db, sid, "intro_status")[0] == status

    async def posted() -> bool:
        return bool(
            sql(db, "SELECT 1 FROM platform.posts WHERE status = 'pending_review'")
        )

    try:
        async with (
            open_deps(settings) as deps,
            build_worker(client, deps, task_queue=queue_name, spawn=made),
        ):
            await made.queue.set_switch(True, reason="a test", by="the test")
            await dispatch(client, queue_name)
            await wait_until(lambda: reached("looks_ready"), "the looks")
            pick(db, sid)
            await dispatch(client, queue_name)
            await wait_until(lambda: reached("spawned"), "the genial")
            # Imported, and hidden: nobody sees it before its owner approves.
            assert sql(db, "SELECT published_at IS NULL FROM agent.personas") == [
                (True,)
            ]
            await dispatch(client, queue_name)  # the intro video
            await wait_until(lambda: intro_is("in_review"), "the intro")
            await wait_until(posted, "the intro post waiting for review")
            workflow, run = reviewing(db)
            handle = client.get_workflow_handle(workflow, run_id=run)
            await handle.signal("review", ReviewDecision(decision="approved"))
            await wait_until(lambda: intro_is("approved"), "the approval")
            await handle.result()
            return handle
    finally:
        await engine.dispose()


def test_the_owner_approving_the_intro_makes_the_genial_public(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(client: Client) -> None:
        await approve_an_intro(client, db, tmp_path, sid)
        # Its daily life has schedules (paused: GENAI_SCHEDULES_ENABLED is off here); its
        # posts have none, they follow its entitlements (ADR 0043).
        [(handle,)] = sql(db, "SELECT handle FROM agent.personas")
        for schedule_id in (f"engage-{handle}", f"reflect-{handle}"):
            await client.get_schedule_handle(schedule_id).describe()
        with pytest.raises(RPCError) as missing:
            await client.get_schedule_handle(f"post-{handle}").describe()
        assert missing.value.status == RPCStatusCode.NOT_FOUND

    on_dev_server(scenario)
    assert sql(db, "SELECT published_at IS NOT NULL FROM agent.personas") == [(True,)]
    # The ticket's four weeks start at the approval: a photo a week.
    assert sql(db, "SELECT status FROM agent.personas") == [("active",)]
    assert sql(
        db,
        "SELECT kind, per_week, source, valid_until - valid_from "
        "FROM platform.genial_entitlements",
    ) == [("photo", 1, "ticket", timedelta(days=28))]
    # Its intro: on the profile, never in a feed.
    assert sql(db, "SELECT status, format, is_intro FROM platform.posts") == [
        ("published", "video", True)
    ]
    assert row_of(db, sid, "ticket", "intro_status") == ("consumed", "approved")


def test_the_owner_rejecting_twice_archives_the_genial_and_refunds_the_ticket(
    db: str, tmp_path: Path
) -> None:
    from genai_social.agents.workflows.models import ReviewDecision
    from genai_social.container import open_deps
    from genai_social.spawn.importing import SpawnImporter
    from genai_social.spawn.pg_store import PostgresSpawnStore
    from tests.integration.spawn_helpers import fake_spawner

    sid = spawn(db, user(db))
    settings = Settings(
        database_url=db,
        spawn_dir=tmp_path / "runs",
        media_dir=tmp_path / "media",
        assets_dir=tmp_path / "assets",
        embedder_backend="fake",
    )

    async def scenario(client: Client) -> None:
        engine = create_engine(db)
        sessions = create_sessions(engine)
        store = PostgresSpawnStore(sessions, tmp_path / "runs")
        made = SpawnRuntime(
            settings=settings,
            sessions=sessions,
            queue=SpawnQueue(sessions),
            ledger=PostgresCostLedger(sessions),
            config=load_spawn_config(),
            importer=SpawnImporter(
                sessions, tmp_path / "assets", build_storage(settings), store.folder
            ),
            spawner_factory=lambda spawn_id: fake_spawner(sessions, tmp_path),
        )
        queue_name = f"spawn-{uuid4()}"

        async def intro_is(status: str) -> bool:
            return row_of(db, sid, "intro_status")[0] == status

        async def reached(status: str) -> bool:
            return status_of(db, sid) == status

        async def archived() -> bool:
            return bool(
                sql(db, "SELECT 1 FROM agent.personas WHERE archived_at IS NOT NULL")
            )

        async def reject() -> None:
            async def waiting() -> bool:
                return bool(
                    sql(
                        db,
                        "SELECT 1 FROM platform.posts WHERE status = 'pending_review'",
                    )
                )

            await wait_until(waiting, "the intro post waiting for review")
            workflow, run = reviewing(db)
            await client.get_workflow_handle(workflow, run_id=run).signal(
                "review", ReviewDecision(decision="rejected", reason="not them")
            )

        try:
            async with (
                open_deps(settings) as deps,
                build_worker(client, deps, task_queue=queue_name, spawn=made),
            ):
                await made.queue.set_switch(True, reason="a test", by="the test")
                await dispatch(client, queue_name)
                await wait_until(lambda: reached("looks_ready"), "the looks")
                pick(db, sid)
                await dispatch(client, queue_name)
                await wait_until(lambda: reached("spawned"), "the genial")
                await dispatch(client, queue_name)
                await wait_until(lambda: intro_is("in_review"), "the first intro")
                await reject()
                await wait_until(lambda: intro_is("remake"), "the remake")
                # The remake is a second video, from a second plan, for free.
                await dispatch(client, queue_name)
                await wait_until(lambda: intro_is("in_review"), "the second intro")

                async def second_post() -> bool:
                    return bool(
                        sql(
                            db,
                            "SELECT 1 FROM platform.posts WHERE status = 'pending_review'",
                        )
                    )

                await wait_until(second_post, "the second intro waiting")
                await reject()
                await wait_until(lambda: intro_is("rejected"), "the second rejection")
                # The status is set first and the genial archived right after (a second
                # step of the activity): wait for it, as the assertions below read both.
                await wait_until(archived, "the genial archived")
        finally:
            await engine.dispose()

    on_dev_server(scenario)
    assert row_of(db, sid, "ticket", "intro_remakes_left", "extra_cap_usd") == (
        "refunded",
        0,
        Decimal("2.5"),
    )
    assert sql(
        db, "SELECT archived_at IS NOT NULL, published_at IS NULL FROM agent.personas"
    ) == [(True, True)]
    assert sql(db, "SELECT status FROM platform.posts ORDER BY created_at") == [
        ("rejected",),
        ("rejected",),
    ]

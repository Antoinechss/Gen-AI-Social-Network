"""The local end-to-end runbook (README), automated.

Fresh migrated Postgres + a Temporal dev server, then the real CLIs as subprocesses:
seed, worker (offline LLM and media, Postgres stores) and `sync_schedules --apply`.
Schedules are created paused (GENAI_SCHEDULES_ENABLED=false) and triggered by hand.
Each persona submits a post; two are approved (published) and one rejected, the
rows are checked in Postgres, real engagement with a new post is captured, the next
post's Observe step sees it, and one engagement tick replies to the seeded human
comments.
"""

import asyncio
import os
import signal
import sys
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from temporalio.client import (
    Client,
    ScheduleActionExecutionStartWorkflow,
    WorkflowHandle,
)

from genai_social.agents.schemas.loop import PostMetrics
from genai_social.agents.workflows.models import (
    EngagementResult,
    MetricsResult,
    PostStatus,
    ReviewDecision,
    StepOutcome,
)
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.agents.workflows.schedules import (
    DISABLED_NOTE,
    METRICS_SCHEDULE_ID,
    schedule_ids,
)
from genai_social.db.engine import Sessions
from genai_social.db.platform import PostgresPlatformClient
from genai_social.dev.seed import COMMENTS, PERSONAS, seed_id
from tests.helpers import on_dev_server, paused_states
from tests.integration.db import ROOT, run_db, sql
from tests.timing import scaled, wait_until

pytestmark = pytest.mark.integration

PERSONA = {p.core.handle: p for p in PERSONAS}
EMBODIED, REJECTED, KNOWLEDGE = "mira_moss", "studio_hands", "fact_orbit"
DECISIONS = {
    EMBODIED: ReviewDecision(decision="approved"),
    REJECTED: ReviewDecision(decision="rejected", reason="off-brand colours"),
    KNOWLEDGE: ReviewDecision(decision="approved"),
}


async def run_cli(env: Mapping[str, str], *args: str) -> str:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        *args,
        cwd=ROOT,
        env=dict(env),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    stdout, _ = await asyncio.wait_for(process.communicate(), scaled(60))
    output = stdout.decode()
    assert process.returncode == 0, f"{' '.join(args)} failed:\n{output}"
    return output


@asynccontextmanager
async def worker_process(
    env: Mapping[str, str], log: Path
) -> AsyncIterator[asyncio.subprocess.Process]:
    with log.open("wb") as out:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "genai_social.agents.workflows.worker",
            cwd=ROOT,
            env=dict(env),
            stdout=out,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            yield process
        finally:
            if process.returncode is None:
                process.send_signal(signal.SIGINT)
                try:
                    await asyncio.wait_for(process.wait(), scaled(10))
                except TimeoutError:
                    process.kill()
                    await process.wait()
            print(f"--- worker log ---\n{log.read_text()}")  # shown on failure


Run = tuple[str, str]
"""(workflow_id, first_execution_run_id)"""


async def started_runs(client: Client, schedule_id: str) -> set[Run]:
    """Runs the schedule started (a running one is listed in both fields)."""
    info = (await client.get_schedule_handle(schedule_id).describe()).info
    actions = [*info.running_actions, *(r.action for r in info.recent_actions)]
    return {
        (a.workflow_id, a.first_execution_run_id)
        for a in actions
        if isinstance(a, ScheduleActionExecutionStartWorkflow)
    }


async def trigger[T](
    client: Client, schedule_id: str, result_type: type[T]
) -> WorkflowHandle[Any, T]:
    """Trigger a schedule by hand and return a handle on the run it started. Runs,
    not workflow ids: ids end in the trigger time to the second, so two triggers in
    the same second start two runs of one workflow id."""
    before = await started_runs(client, schedule_id)
    await client.get_schedule_handle(schedule_id).trigger()
    new: set[Run] = set()

    async def has_started() -> bool:
        new.update(await started_runs(client, schedule_id) - before)
        return bool(new)

    await wait_until(has_started, f"{schedule_id} to start a workflow")
    [(workflow_id, run_id)] = new
    return client.get_workflow_handle(
        workflow_id, run_id=run_id, result_type=result_type
    )


async def observed_posts(
    client: Client, run: WorkflowHandle[Any, Any]
) -> dict[UUID, PostMetrics]:
    """Posts in the Observation returned by the run's `observe` activity, decoded
    from its history."""
    observe_events: set[int] = set()
    async for event in run.fetch_history_events():
        if event.HasField("activity_task_scheduled_event_attributes"):
            scheduled = event.activity_task_scheduled_event_attributes
            if scheduled.activity_type.name == "observe":
                observe_events.add(event.event_id)
        elif event.HasField("activity_task_completed_event_attributes"):
            completed = event.activity_task_completed_event_attributes
            if completed.scheduled_event_id in observe_events:
                [outcome] = await client.data_converter.decode(
                    completed.result.payloads, [StepOutcome]
                )
                assert outcome.ctx.observation is not None
                return {p.post_id: p for p in outcome.ctx.observation.recent_posts}
    raise AssertionError(f"{run.id} has no completed observe activity")


def observe(db: str, handle: str) -> set[UUID]:
    """What the persona's next Observe step sees as its published posts."""

    async def main(sessions: Sessions) -> set[UUID]:
        observation = await PostgresPlatformClient(sessions).observe(
            PERSONA[handle].core.id
        )
        return {p.post_id for p in observation.recent_posts}

    return run_db(db, main)


def engage_with(db: str, post_id: object) -> None:
    """Two users watch a post; one likes it and the other saves it."""
    for username, watch_time_ms, table, columns, value in (
        ("e2e_one", 2000, "reactions", "user_id, post_id, type", ", 'like'"),
        ("e2e_two", 5000, "saves", "user_id, post_id", ""),
    ):
        [(user_id,)] = sql(
            db,
            "INSERT INTO platform.users (id, username) "
            "VALUES (gen_random_uuid(), %s) RETURNING id",
            username,
        )
        sql(
            db,
            "INSERT INTO platform.views (view_id, post_id, user_id, watch_time_ms, "
            "completion) VALUES (gen_random_uuid(), %s, %s, %s, 1)",
            post_id,
            user_id,
            watch_time_ms,
        )
        sql(
            db,
            f"INSERT INTO platform.{table} ({columns}) VALUES (%s, %s{value})",
            user_id,
            post_id,
        )


def reviewed_post(db: str, handle: str) -> tuple[Any, ...]:
    """(id, status, rejection_reason, published) of the persona's reviewed post."""
    [row] = sql(
        db,
        "SELECT id, status, rejection_reason, published_at IS NOT NULL "
        "FROM platform.posts WHERE persona_id = %s AND id <> %s "
        "AND status <> 'pending_review'",
        PERSONA[handle].core.id,
        seed_id(f"post/{handle}"),
    )
    return row


async def await_review(
    handle: WorkflowHandle[Any, PostStatus], worker: asyncio.subprocess.Process
) -> None:
    async def awaiting() -> bool:
        assert worker.returncode is None, "worker exited early"
        status = await handle.query(PostWorkflow.status)
        assert status.outcome not in ("failed", "dropped"), status
        return status.outcome == "awaiting_review"

    await wait_until(awaiting, f"{handle.id} to await review")


def test_local_end_to_end(db: str, tmp_path: Path) -> None:
    env = {
        **os.environ,
        "GENAI_DATABASE_URL": db,
        "GENAI_LLM_BACKEND": "fake",
        "GENAI_MEDIA_BACKEND": "fake",
        "GENAI_EMBEDDER_BACKEND": "fake",
        "GENAI_SCHEDULES_ENABLED": "false",
        # Otherwise it could also run on its own during the test.
        "GENAI_METRICS_SCHEDULE_ENABLED": "false",
    }
    next_observed: dict[UUID, PostMetrics] = {}

    async def scenario(client: Client) -> dict[str, PostStatus]:
        env["TEMPORAL_ADDRESS"] = client.service_client.config.target_host
        await run_cli(env, "genai_social.dev.seed")
        async with worker_process(env, tmp_path / "worker.log") as worker:
            synced = await run_cli(
                env, "genai_social.agents.workflows.sync_schedules", "--apply"
            )
            assert synced.startswith(DISABLED_NOTE), synced
            assert f"create   {METRICS_SCHEDULE_ID}" in synced, synced
            for handle in PERSONA:
                for schedule_id in schedule_ids(handle):
                    assert f"create   {schedule_id}" in synced, synced
                assert await paused_states(client, handle) == [True] * 3

            # Paused schedules still run when triggered by hand.
            posts = {
                handle: await trigger(client, f"post-{handle}", PostStatus)
                for handle in PERSONA
            }
            for post in posts.values():
                await await_review(post, worker)
            # Each pending post records the exact run waiting for its review.
            for handle, post in posts.items():
                assert sql(
                    db,
                    "SELECT workflow_id, workflow_run_id FROM platform.posts "
                    "WHERE persona_id = %s AND status = 'pending_review'",
                    PERSONA[handle].core.id,
                ) == [(post.id, post.run_id)]
            for handle, post in posts.items():
                await post.signal(PostWorkflow.review, DECISIONS[handle])
            results = {handle: await post.result() for handle, post in posts.items()}

            # Real engagement is captured for the two new posts, not the seeded ones.
            engage_with(db, reviewed_post(db, EMBODIED)[0])
            captured = await (
                await trigger(client, METRICS_SCHEDULE_ID, MetricsResult)
            ).result()
            assert (captured.snapshots, captured.pruned) == (2, 0)

            # The next post's Observe step sees the new post and its engagement.
            next_post = await trigger(client, f"post-{EMBODIED}", PostStatus)
            await await_review(next_post, worker)
            next_observed.update(await observed_posts(client, next_post))

            engaged = await (
                await trigger(client, f"engage-{KNOWLEDGE}", EngagementResult)
            ).result()
            assert engaged.dropped == ()
        return results

    results = on_dev_server(scenario)
    assert {h: r.outcome for h, r in results.items()} == {
        h: d.decision for h, d in DECISIONS.items()
    }

    # Approved posts are published, in memory and observable; the rejected one is not.
    for handle in (EMBODIED, KNOWLEDGE):
        post_id, status, reason, published = reviewed_post(db, handle)
        assert (status, reason, published) == ("published", None, True)
        assert sql(
            db,
            "SELECT status FROM agent.post_memory WHERE post_id = %s",
            post_id,
        ) == [("approved",)]
        assert post_id in observe(db, handle)
        if handle == EMBODIED:
            new, seeded = (
                next_observed[post_id],
                next_observed[seed_id(f"post/{handle}")],
            )
            assert (new.views, new.likes, new.saves) == (2, 1, 1)
            assert new.avg_watch_time_s == 3.5
            assert (seeded.views, seeded.likes, seeded.saves) == (120, 14, 9)

    post_id, status, reason, published = reviewed_post(db, REJECTED)
    assert (status, reason, published) == ("rejected", "off-brand colours", False)
    assert post_id not in observe(db, REJECTED)
    rejected_id = PERSONA[REJECTED].core.id
    assert sql(
        db, "SELECT count(*) FROM agent.post_memory WHERE persona_id = %s", rejected_id
    ) == [(0,)]
    [(feedback,)] = sql(
        db,
        "SELECT feedback FROM agent.review_feedback WHERE persona_id = %s",
        rejected_id,
    )
    assert isinstance(feedback, str) and "off-brand colours" in feedback

    life_events = {
        handle: sql(
            db,
            "SELECT count(*) FROM agent.life_events WHERE persona_id = %s",
            persona.core.id,
        )
        for handle, persona in PERSONA.items()
    }
    assert life_events == {EMBODIED: [(1,)], REJECTED: [(0,)], KNOWLEDGE: [(1,)]}

    # Engagement: each seeded human comment answered once, as an agent reply.
    replies = sql(
        db,
        "SELECT r.parent_id, a.comment_id FROM platform.comments r "
        "JOIN agent.replies a ON a.reply_id = r.id "
        "WHERE r.author_is_agent AND r.author_handle = %s",
        KNOWLEDGE,
    )
    assert len(replies) == len(COMMENTS[KNOWLEDGE])
    assert all(parent == comment for parent, comment in replies)
    assert sql(
        db,
        "SELECT count(*) FROM agent.engagement_cursors WHERE persona_id = %s",
        PERSONA[KNOWLEDGE].core.id,
    ) == [(0,)]  # reply loop v2 reads the unanswered comments, it keeps no cursor

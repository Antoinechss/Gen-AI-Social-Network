"""The local end-to-end runbook (README), automated.

Fresh migrated Postgres + a Temporal dev server, then the real CLIs as subprocesses:
seed, worker (offline LLM and media, Postgres stores) and `sync_schedules --apply`.
Each persona's post schedule is triggered by hand, the review signal is sent, and
the resulting rows are checked in Postgres; then one engagement tick replies to the
seeded human comments.
"""

import asyncio
import os
import signal
import sys
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from temporalio.client import (
    Client,
    ScheduleActionExecutionStartWorkflow,
    WorkflowHandle,
)

from genai_social.agents.workflows.models import (
    EngagementResult,
    PostStatus,
    ReviewDecision,
)
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.agents.workflows.schedules import schedule_ids
from genai_social.dev.seed import COMMENTS, PERSONAS
from tests.helpers import on_dev_server
from tests.integration.db import ROOT, sql
from tests.timing import scaled, wait_until

pytestmark = pytest.mark.integration

PERSONA = {p.core.handle: p for p in PERSONAS}
EMBODIED, PARTIAL, KNOWLEDGE = "mira_moss", "studio_hands", "fact_orbit"
DECISIONS = {
    EMBODIED: ReviewDecision(decision="approved"),
    PARTIAL: ReviewDecision(decision="rejected", reason="off-brand colours"),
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


async def triggered_workflow_id(client: Client, schedule_id: str) -> str:
    """Trigger a schedule by hand and return the id of the workflow it started."""
    handle = client.get_schedule_handle(schedule_id)
    await handle.trigger()
    started: list[str] = []

    async def has_started() -> bool:
        info = (await handle.describe()).info
        actions = [*info.running_actions, *(r.action for r in info.recent_actions)]
        started[:] = [
            a.workflow_id
            for a in actions
            if isinstance(a, ScheduleActionExecutionStartWorkflow)
        ]
        return bool(started)

    await wait_until(has_started, f"{schedule_id} to start a workflow")
    return started[-1]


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
    }

    async def scenario(client: Client) -> dict[str, PostStatus]:
        env["TEMPORAL_ADDRESS"] = client.service_client.config.target_host
        await run_cli(env, "genai_social.dev.seed")
        async with worker_process(env, tmp_path / "worker.log") as worker:
            synced = await run_cli(
                env, "genai_social.agents.workflows.sync_schedules", "--apply"
            )
            for handle in PERSONA:
                for schedule_id in schedule_ids(handle):
                    assert f"create   {schedule_id}" in synced, synced

            posts: dict[str, WorkflowHandle[Any, PostStatus]] = {}
            for handle in PERSONA:
                workflow_id = await triggered_workflow_id(client, f"post-{handle}")
                posts[handle] = client.get_workflow_handle(
                    workflow_id, result_type=PostStatus
                )
            for post in posts.values():
                await await_review(post, worker)
            for handle, post in posts.items():
                await post.signal(PostWorkflow.review, DECISIONS[handle])
            results = {handle: await post.result() for handle, post in posts.items()}

            engage_id = await triggered_workflow_id(client, f"engage-{KNOWLEDGE}")
            engaged = await client.get_workflow_handle(
                engage_id, result_type=EngagementResult
            ).result()
            assert engaged.dropped == ()
        return results

    results = on_dev_server(scenario)
    assert {h: r.outcome for h, r in results.items()} == {
        h: d.decision for h, d in DECISIONS.items()
    }

    for handle, persona in PERSONA.items():
        pid = persona.core.id
        pending = sql(
            db,
            "SELECT id FROM platform.posts WHERE persona_id = %s "
            "AND published_at IS NULL",
            pid,
        )
        assert pending, f"@{handle}: no post submitted for review"
        memory = sql(
            db,
            "SELECT post_id, status FROM agent.post_memory WHERE persona_id = %s",
            pid,
        )
        if DECISIONS[handle].decision == "approved":
            [(post_id, status)] = memory
            assert (post_id,) in pending and status == "approved"
        else:
            assert memory == []
        [(events,)] = sql(
            db, "SELECT count(*) FROM agent.life_events WHERE persona_id = %s", pid
        )
        assert events == (1 if handle == EMBODIED else 0)

    [(feedback,)] = sql(
        db,
        "SELECT feedback FROM agent.review_feedback WHERE persona_id = %s",
        PERSONA[PARTIAL].core.id,
    )
    assert isinstance(feedback, str) and "off-brand colours" in feedback

    # Engagement: each seeded human comment answered once, as an agent reply.
    knowledge_id = PERSONA[KNOWLEDGE].core.id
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
        knowledge_id,
    ) == [(1,)]

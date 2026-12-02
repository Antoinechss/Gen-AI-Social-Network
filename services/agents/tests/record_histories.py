"""Record happy-path workflow histories for the replay test.

Usage: uv run python -m tests.record_histories [--force]

Records only missing histories; --force re-records all of them.

Only re-record for an intentional change that is guarded with workflow.patched()
or deployed with no PostWorkflow in flight (see CLAUDE.md, "Workflow determinism").
"""

import asyncio
import sys
from pathlib import Path
from uuid import uuid4

from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment

from genai_social.agents.schemas.engagement import ReplyBatch, ReplyDraft
from genai_social.agents.schemas.loop import EngagementConfig
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.engagement_workflow import EngagementWorkflow
from genai_social.agents.workflows.media_sync_workflow import MediaSyncWorkflow
from genai_social.agents.workflows.metrics_workflow import MetricsWorkflow
from genai_social.agents.workflows.models import ReviewDecision
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.agents.workflows.worker import build_worker
from tests.helpers import (
    EMBODIED_KNOWLEDGE,
    FACELESS,
    FACELESS_KNOWLEDGE,
    PARTIAL,
    human_comment,
    setup,
)
from tests.timing import wait_for_event, wait_until

HISTORIES_DIR = Path(__file__).parent / "histories"

# Together these cover every pipeline step, local steps and the approval hook.
SCENARIOS: dict[str, Persona] = {
    "embodied_knowledge_approved": EMBODIED_KNOWLEDGE,
    "partial_approved": PARTIAL,
    "faceless_approved": FACELESS,
    "faceless_approved_costs_tagged": FACELESS,  # after the tag-cost-outcome patch
    # After the checks-before-media patch:
    "partial_checks_before_media": PARTIAL,
    "embodied_knowledge_checks_before_media": EMBODIED_KNOWLEDGE,
    "faceless_knowledge_checks_before_media": FACELESS_KNOWLEDGE,
}


async def record(name: str, persona: Persona, env: WorkflowEnvironment) -> Path:
    fakes = setup(persona)
    task_queue = f"record-{uuid4()}"
    async with build_worker(env.client, fakes.deps, task_queue=task_queue):
        handle = await env.client.start_workflow(
            PostWorkflow.run, persona.core.id, id=f"post-{name}", task_queue=task_queue
        )
        await wait_for_event(fakes.platform.submitted_event, "submission for review")

        async def awaiting_review() -> bool:
            status = await handle.query(PostWorkflow.status)
            return status.outcome == "awaiting_review"

        await wait_until(awaiting_review, "awaiting_review")
        await handle.signal(PostWorkflow.review, ReviewDecision(decision="approved"))
        await handle.result()
        history = await handle.fetch_history()
    path = HISTORIES_DIR / f"post_workflow_{name}.json"
    path.write_text(history.to_json())
    return path


async def record_engagement(env: WorkflowEnvironment) -> Path:
    """Two human comments and one agent comment; one reply passes checks, one is dropped."""
    comments = [
        human_comment("Can I swap lentils for chickpeas?", likes=4),
        human_comment("Check my link: www.spam.io", likes=2),
        human_comment("Agent collab?", likes=9, agent=True),
    ]
    drafts = ReplyBatch(
        replies=(
            ReplyDraft(comment_id=comments[0].comment_id, text="Yes! Same cook time."),
            ReplyDraft(comment_id=comments[1].comment_id, text="see www.nova.ai"),
        )
    )
    fakes = setup(FACELESS, drafts)
    fakes.platform.comments = comments
    task_queue = f"record-{uuid4()}"
    async with build_worker(env.client, fakes.deps, task_queue=task_queue):
        handle = await env.client.start_workflow(
            EngagementWorkflow.run,
            args=[FACELESS.core.id, EngagementConfig()],
            id="engage-replies",
            task_queue=task_queue,
        )
        await handle.result()
        history = await handle.fetch_history()
    path = HISTORIES_DIR / "engagement_workflow_replies.json"
    path.write_text(history.to_json())
    return path


async def record_metrics(env: WorkflowEnvironment) -> Path:
    task_queue = f"record-{uuid4()}"
    async with build_worker(env.client, setup(FACELESS).deps, task_queue=task_queue):
        handle = await env.client.start_workflow(
            MetricsWorkflow.run, id="platform-metrics", task_queue=task_queue
        )
        await handle.result()
        history = await handle.fetch_history()
    path = HISTORIES_DIR / "metrics_workflow_captured.json"
    path.write_text(history.to_json())
    return path


async def record_media_sync(env: WorkflowEnvironment) -> Path:
    task_queue = f"record-{uuid4()}"
    async with build_worker(env.client, setup(FACELESS).deps, task_queue=task_queue):
        handle = await env.client.start_workflow(
            MediaSyncWorkflow.run, id="platform-media", task_queue=task_queue
        )
        await handle.result()
        history = await handle.fetch_history()
    path = HISTORIES_DIR / "media_sync_workflow_synced.json"
    path.write_text(history.to_json())
    return path


async def main(force: bool) -> None:
    HISTORIES_DIR.mkdir(exist_ok=True)
    env = await WorkflowEnvironment.start_time_skipping(
        data_converter=pydantic_data_converter
    )
    async with env:
        for name, persona in SCENARIOS.items():
            if force or not (HISTORIES_DIR / f"post_workflow_{name}.json").exists():
                print(f"recorded {await record(name, persona, env)}")
        if force or not (HISTORIES_DIR / "engagement_workflow_replies.json").exists():
            print(f"recorded {await record_engagement(env)}")
        if force or not (HISTORIES_DIR / "metrics_workflow_captured.json").exists():
            print(f"recorded {await record_metrics(env)}")
        if force or not (HISTORIES_DIR / "media_sync_workflow_synced.json").exists():
            print(f"recorded {await record_media_sync(env)}")


if __name__ == "__main__":
    # Existing histories are never overwritten unless --force is given: they must keep
    # representing what already-running workflows look like.
    asyncio.run(main(force="--force" in sys.argv))

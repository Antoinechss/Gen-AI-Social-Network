"""Worker entrypoint: `uv run python -m genai_social.agents.workflows.worker`.

Env: TEMPORAL_ADDRESS (default localhost:7233), TEMPORAL_NAMESPACE (default "default"),
plus the GENAI_* settings that pick each port's backend (see genai_social.container).
"""

import asyncio
import logging
import os

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.worker import Worker

from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.workflows.activities import PostingActivities
from genai_social.agents.workflows.common import TASK_QUEUE
from genai_social.agents.workflows.cost_activities import CostActivities
from genai_social.agents.workflows.engagement_activities import EngagementActivities
from genai_social.agents.workflows.engagement_workflow import EngagementWorkflow
from genai_social.agents.workflows.media_sync_activities import MediaSyncActivities
from genai_social.agents.workflows.media_sync_workflow import MediaSyncWorkflow
from genai_social.agents.workflows.metrics_activities import MetricsActivities
from genai_social.agents.workflows.metrics_workflow import MetricsWorkflow
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.agents.workflows.reflection_activities import ReflectionActivities
from genai_social.agents.workflows.reflection_workflow import ReflectionWorkflow
from genai_social.container import open_deps
from genai_social.settings import BackendNotReady, get_settings

WORKFLOWS = [
    PostWorkflow,
    EngagementWorkflow,
    ReflectionWorkflow,
    MetricsWorkflow,
    MediaSyncWorkflow,
]

logger = logging.getLogger(__name__)


def build_worker(
    client: Client, deps: PipelineDeps, task_queue: str = TASK_QUEUE
) -> Worker:
    return Worker(
        client,
        task_queue=task_queue,
        workflows=WORKFLOWS,
        activities=[
            *PostingActivities(deps).all(),
            *EngagementActivities(deps).all(),
            *ReflectionActivities(deps).all(),
            *MetricsActivities(deps).all(),
            *CostActivities(deps).all(),
            *MediaSyncActivities(deps).all(),
        ],
    )


async def connect() -> Client:
    return await Client.connect(
        os.environ.get("TEMPORAL_ADDRESS", "localhost:7233"),
        namespace=os.environ.get("TEMPORAL_NAMESPACE", "default"),
        data_converter=pydantic_data_converter,
    )


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    try:
        settings.check_credentials()
    except BackendNotReady as exc:
        raise SystemExit(f"worker not started: {exc}") from None
    client = await connect()
    try:
        async with open_deps(settings) as deps:
            worker = build_worker(client, deps)
            logger.info(
                "worker listening on task queue %r (llm=%s, media=%s, embedder=%s)",
                TASK_QUEUE,
                settings.llm_backend,
                settings.media_backend,
                settings.embedder_backend,
            )
            await worker.run()
    except BackendNotReady as exc:
        raise SystemExit(f"worker not started: {exc}") from None


if __name__ == "__main__":
    asyncio.run(main())

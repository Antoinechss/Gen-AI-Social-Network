"""Worker entrypoint: `uv run python -m genai_social.agents.workflows.worker`.

Env: the TEMPORAL_* settings (see genai_social.temporal_client), plus the GENAI_* settings
that pick each port's backend (see genai_social.container).
"""

import asyncio
import logging

from temporalio.client import Client
from temporalio.worker import Worker

from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.workflows.activities import PostingActivities
from genai_social.agents.workflows.common import TASK_QUEUE
from genai_social.agents.workflows.cost_activities import CostActivities
from genai_social.agents.workflows.engagement_activities import EngagementActivities
from genai_social.agents.workflows.engagement_workflow import EngagementWorkflow
from genai_social.agents.workflows.entitlement_activities import EntitlementActivities
from genai_social.agents.workflows.entitlement_workflow import EntitledPostsWorkflow
from genai_social.agents.workflows.genial_requests_activities import (
    GenialRequestsActivities,
)
from genai_social.agents.workflows.genial_requests_workflow import (
    GenialRequestsWorkflow,
)
from genai_social.agents.workflows.imported_post_workflow import ImportedPostWorkflow
from genai_social.agents.workflows.media_sync_activities import MediaSyncActivities
from genai_social.agents.workflows.media_sync_workflow import MediaSyncWorkflow
from genai_social.agents.workflows.metrics_activities import MetricsActivities
from genai_social.agents.workflows.metrics_workflow import MetricsWorkflow
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.agents.workflows.reflection_activities import ReflectionActivities
from genai_social.agents.workflows.reflection_workflow import ReflectionWorkflow
from genai_social.agents.workflows.spawn_activities import SpawnActivities
from genai_social.agents.workflows.spawn_workflow import (
    SpawnDispatchWorkflow,
    SpawnIntroReviewWorkflow,
    SpawnPhaseWorkflow,
)
from genai_social.container import build_storage, open_deps
from genai_social.personas.erase import GenialErasure
from genai_social.personas.old_runs import TemporalRuns
from genai_social.settings import BackendNotReady, get_settings
from genai_social.spawn.server import SpawnRuntime, open_spawn_runtime
from genai_social.temporal_client import connect

WORKFLOWS = [
    PostWorkflow,
    EngagementWorkflow,
    ReflectionWorkflow,
    MetricsWorkflow,
    MediaSyncWorkflow,
    ImportedPostWorkflow,
    SpawnDispatchWorkflow,
    SpawnPhaseWorkflow,
    SpawnIntroReviewWorkflow,
    EntitledPostsWorkflow,
    GenialRequestsWorkflow,
]

logger = logging.getLogger(__name__)


def build_worker(
    client: Client,
    deps: PipelineDeps,
    task_queue: str = TASK_QUEUE,
    spawn: SpawnRuntime | None = None,
    *,
    schedules_enabled: bool = False,
    erasure: GenialErasure | None = None,
) -> Worker:
    """`spawn`: what the spawn workflows' activities need (docs/plans/spawn-wiring.md).
    `schedules_enabled`: GENAI_SCHEDULES_ENABLED, which also lets spawned genials post.
    `erasure`: what erases the genials their owner deleted (ADR 0075)."""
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
            *EntitlementActivities(deps, enabled=schedules_enabled).all(),
            *MediaSyncActivities(deps).all(),
            *(SpawnActivities(spawn, deps).all() if spawn else []),
            *(GenialRequestsActivities(erasure).all() if erasure else []),
        ],
    )


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    try:
        settings.check_credentials()
    except BackendNotReady as exc:
        raise SystemExit(f"worker not started: {exc}") from None
    try:
        client = await connect(settings)
        async with open_deps(settings) as deps, open_spawn_runtime(settings) as spawn:
            erasure = GenialErasure(
                sessions=spawn.sessions,
                storage=build_storage(settings),
                public_sync=deps.public_media.sync,
                assets_dir=settings.assets_dir,
                runs=TemporalRuns(client),
            )
            worker = build_worker(
                client,
                deps,
                spawn=spawn,
                schedules_enabled=settings.schedules_enabled,
                erasure=erasure,
            )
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

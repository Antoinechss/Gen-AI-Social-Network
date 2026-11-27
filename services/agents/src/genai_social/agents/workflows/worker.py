"""Worker entrypoint: `uv run python -m genai_social.agents.workflows.worker`.

Env: TEMPORAL_ADDRESS (default localhost:7233), TEMPORAL_NAMESPACE (default "default").
"""

import asyncio
import logging
import os
from typing import Any, cast

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.worker import Worker

from genai_social.agents.reasoning.ports import (
    LLMClient,
    MediaClient,
    MemoryStore,
    PersonaRepository,
    PipelineDeps,
    PlatformClient,
)
from genai_social.agents.workflows.activities import PostingActivities
from genai_social.agents.workflows.common import TASK_QUEUE
from genai_social.agents.workflows.engagement_activities import EngagementActivities
from genai_social.agents.workflows.engagement_workflow import EngagementWorkflow
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.agents.workflows.reflection_activities import ReflectionActivities
from genai_social.agents.workflows.reflection_workflow import ReflectionWorkflow

WORKFLOWS = [PostWorkflow, EngagementWorkflow, ReflectionWorkflow]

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
        ],
    )


class _Unconfigured:
    """Placeholder port: the worker starts, but any call raises NotImplementedError."""

    def __init__(self, port: str) -> None:
        self._port = port

    def __getattr__(self, name: str) -> Any:
        raise NotImplementedError(
            f"{self._port}.{name}: no real implementation wired yet"
        )


def unconfigured_deps() -> PipelineDeps:
    # TODO: replace with real LiteLLM / media / Postgres / platform clients.
    return PipelineDeps(
        llm=cast(LLMClient, _Unconfigured("LLMClient")),
        media=cast(MediaClient, _Unconfigured("MediaClient")),
        memory=cast(MemoryStore, _Unconfigured("MemoryStore")),
        platform=cast(PlatformClient, _Unconfigured("PlatformClient")),
        personas=cast(PersonaRepository, _Unconfigured("PersonaRepository")),
    )


async def connect() -> Client:
    return await Client.connect(
        os.environ.get("TEMPORAL_ADDRESS", "localhost:7233"),
        namespace=os.environ.get("TEMPORAL_NAMESPACE", "default"),
        data_converter=pydantic_data_converter,
    )


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    client = await connect()
    worker = build_worker(client, unconfigured_deps())
    logger.info("worker listening on task queue %r", TASK_QUEUE)
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())

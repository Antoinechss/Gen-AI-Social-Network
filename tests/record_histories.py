"""Record PostWorkflow happy-path histories for the replay test.

Usage: uv run python -m tests.record_histories

Only re-record for an intentional change that is guarded with workflow.patched()
or deployed with no PostWorkflow in flight (see CLAUDE.md, "Workflow determinism").
"""

import asyncio
from pathlib import Path
from uuid import uuid4

from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment

from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.models import ReviewDecision
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.agents.workflows.worker import build_worker
from tests.helpers import EMBODIED_KNOWLEDGE, FACELESS, PARTIAL, setup

HISTORIES_DIR = Path(__file__).parent / "histories"

# Together these cover every pipeline step, local steps and the approval hook.
SCENARIOS: dict[str, Persona] = {
    "embodied_knowledge_approved": EMBODIED_KNOWLEDGE,
    "partial_approved": PARTIAL,
    "faceless_approved": FACELESS,
}


async def record(name: str, persona: Persona, env: WorkflowEnvironment) -> Path:
    fakes = setup(persona)
    task_queue = f"record-{uuid4()}"
    async with build_worker(env.client, fakes.deps, task_queue=task_queue):
        handle = await env.client.start_workflow(
            PostWorkflow.run, persona.core.id, id=f"post-{name}", task_queue=task_queue
        )
        while (await handle.query(PostWorkflow.status)).outcome != "awaiting_review":
            await asyncio.sleep(0.05)
        await handle.signal(PostWorkflow.review, ReviewDecision(decision="approved"))
        await handle.result()
        history = await handle.fetch_history()
    path = HISTORIES_DIR / f"post_workflow_{name}.json"
    path.write_text(history.to_json())
    return path


async def main() -> None:
    HISTORIES_DIR.mkdir(exist_ok=True)
    env = await WorkflowEnvironment.start_time_skipping(
        data_converter=pydantic_data_converter
    )
    async with env:
        for name, persona in SCENARIOS.items():
            print(f"recorded {await record(name, persona, env)}")


if __name__ == "__main__":
    asyncio.run(main())

"""Record the spawn workflows' histories for the replay test (tests/test_replay.py).

Usage: uv run python -m tests.record_spawn_histories [--force]

Needs the test Postgres (docker compose up -d). Records only missing histories. As for the
other workflows (CLAUDE.md, "Workflow determinism"), only re-record for a change that is
patched, or deployed with no spawn workflow in flight.
"""

import asyncio
import sys
import tempfile
from pathlib import Path
from typing import Any
from uuid import uuid4

from alembic import command
from temporalio.client import WorkflowHandle
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment

from genai_social.agents.workflows.spawn_workflow import SpawnDispatchWorkflow
from genai_social.agents.workflows.worker import build_worker
from tests.helpers import OTHER_CHARACTER, setup
from tests.integration.db import alembic_config, fresh_database
from tests.integration.spawn_helpers import FakeImporter, row_of, spawn, user
from tests.integration.test_spawn_workflows import runtime
from tests.timing import wait_until

HISTORIES_DIR = Path(__file__).parent / "histories"
DISPATCH = HISTORIES_DIR / "spawn_dispatch_workflow_started.json"
PHASE = HISTORIES_DIR / "spawn_phase_workflow_looks.json"


async def save(handle: "WorkflowHandle[Any, Any]", path: Path) -> None:
    path.write_text((await handle.fetch_history()).to_json())
    print(f"recorded {path}")


async def main(force: bool) -> None:
    if not force and DISPATCH.exists() and PHASE.exists():
        return
    HISTORIES_DIR.mkdir(exist_ok=True)
    with fresh_database("record_spawn") as url, tempfile.TemporaryDirectory() as folder:
        await asyncio.to_thread(command.upgrade, alembic_config(url), "head")
        spawn_id = spawn(url, user(url))
        env = await WorkflowEnvironment.start_local(
            data_converter=pydantic_data_converter
        )
        async with env:
            made, engine = runtime(url, Path(folder), FakeImporter(url))
            task_queue = f"record-{uuid4()}"
            try:
                async with build_worker(
                    env.client,
                    setup(OTHER_CHARACTER).deps,
                    task_queue=task_queue,
                    spawn=made,  # type: ignore[arg-type]
                ):
                    await made.queue.set_switch(
                        True, reason="recording", by="the script"
                    )
                    dispatch = await env.client.start_workflow(
                        SpawnDispatchWorkflow.run,
                        id="platform-spawn-dispatch",
                        task_queue=task_queue,
                    )
                    await dispatch.result()

                    async def ready() -> bool:
                        return row_of(url, spawn_id, "status")[0] == "looks_ready"

                    await wait_until(ready, "the looks")
                    await save(dispatch, DISPATCH)
                    phase = env.client.get_workflow_handle(f"spawn-{spawn_id}-looks-0")
                    await phase.result()
                    await save(phase, PHASE)
            finally:
                await engine.dispose()  # type: ignore[attr-defined]


if __name__ == "__main__":
    asyncio.run(main("--force" in sys.argv))

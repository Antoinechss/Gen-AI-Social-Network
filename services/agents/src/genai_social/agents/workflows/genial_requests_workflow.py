"""GenialRequestsWorkflow: carries out what owners asked of their genials (ADR 0075).

services/api can't reach Temporal, so a request is a row; this runs every minute and acts on
it. Today: erasing the genials their owner deleted, or whose owner's account was erased.
"""

from datetime import timedelta

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from genai_social.agents.workflows.common import DEFAULT_RETRY
    from genai_social.agents.workflows.genial_requests_activities import (
        GenialRequestsActivities,
    )

ERASE_TIMEOUT = timedelta(minutes=10)


@workflow.defn
class GenialRequestsWorkflow:
    @workflow.run
    async def run(self) -> dict[str, list[str]]:
        return await workflow.execute_activity_method(
            GenialRequestsActivities.erase,
            start_to_close_timeout=ERASE_TIMEOUT,
            retry_policy=DEFAULT_RETRY,
        )

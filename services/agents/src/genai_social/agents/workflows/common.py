"""Settings and error handling shared by all agent workflows and activities."""

from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.llm_output import OutputValidationError
from genai_social.agents.reasoning.ports import BudgetExceeded

TASK_QUEUE = "agents"

STEP_FAILED = "StepFailed"
NON_TRANSIENT = "NonTransientError"
OUTPUT_INVALID = "OutputValidationError"
BUDGET_EXCEEDED = "BudgetExceeded"
BUDGET_SKIP_PATCH = "skip-step-on-budget-exceeded"
"""workflow.patched() id: before it, BudgetExceeded failed the workflow."""
NON_RETRYABLE = [STEP_FAILED, NON_TRANSIENT, "NotImplementedError"]

DEFAULT_TIMEOUT = timedelta(minutes=2)
DEFAULT_RETRY = RetryPolicy(maximum_attempts=3, non_retryable_error_types=NON_RETRYABLE)


def step_failed_error(exc: StepFailed) -> ApplicationError:
    return ApplicationError(str(exc), type=STEP_FAILED, non_retryable=True)


def output_invalid_error(exc: OutputValidationError) -> ApplicationError:
    return ApplicationError(str(exc), type=OUTPUT_INVALID, non_retryable=True)


def budget_exceeded_error(exc: BudgetExceeded) -> ApplicationError:
    return ApplicationError(str(exc), type=BUDGET_EXCEEDED, non_retryable=True)


def skipped_for_budget(exc: ActivityError) -> str | None:
    """Workflow side: why the activity was skipped, if a budget stopped it; None for
    any other failure. Only reached (and the patch marker only recorded) on failures."""
    cause = exc.cause
    if not isinstance(cause, ApplicationError) or cause.type != BUDGET_EXCEEDED:
        return None
    return cause.message if workflow.patched(BUDGET_SKIP_PATCH) else None


@contextmanager
def step_failed_is_non_retryable() -> Iterator[None]:
    """Turn StepFailed, BudgetExceeded, and LLM output still invalid after the model's
    own retries, into non-retryable ApplicationErrors."""
    try:
        yield
    except StepFailed as exc:
        raise step_failed_error(exc) from exc
    except OutputValidationError as exc:
        raise output_invalid_error(exc) from exc
    except BudgetExceeded as exc:
        raise budget_exceeded_error(exc) from exc


async def call[S, P, R](method: Callable[[S, P], Awaitable[R]], arg: P) -> R:
    """Run an activity method from a workflow with the default timeout and retry policy."""
    return await workflow.execute_activity_method(
        method, arg, start_to_close_timeout=DEFAULT_TIMEOUT, retry_policy=DEFAULT_RETRY
    )

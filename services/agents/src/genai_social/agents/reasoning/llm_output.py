"""Structured-output validation with model feedback, shared by every LLMClient.

The model's raw answer is validated against the output type (with an optional
validation context). On failure the validation errors are sent back to the model,
up to MAX_OUTPUT_RETRIES times; after that OutputValidationError is raised, which
activities treat as non-retryable.
"""

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from pydantic import BaseModel, ValidationError

MAX_OUTPUT_RETRIES = 2


class OutputValidationError(Exception):
    """The model kept producing invalid output after MAX_OUTPUT_RETRIES retries."""


async def validate_with_retries[T: BaseModel](
    complete: Callable[[str], Awaitable[Any]],
    prompt: str,
    output_type: type[T],
    validation_context: Mapping[str, object] | None = None,
    max_retries: int = MAX_OUTPUT_RETRIES,
) -> T:
    """Call `complete(prompt)` and validate; feed errors back and retry on failure."""
    attempt_prompt = prompt
    for attempt in range(max_retries + 1):
        raw = await complete(attempt_prompt)
        try:
            return output_type.model_validate(
                raw, context=dict(validation_context or {})
            )
        except ValidationError as exc:
            last_error = exc
            attempt_prompt = (
                f"{prompt}\n\nYour previous answer (attempt {attempt + 1}) failed "
                f"validation. Fix these errors and answer again:\n{exc}"
            )
    raise OutputValidationError(
        f"{output_type.__name__} invalid after {max_retries} retries: {last_error}"
    ) from last_error

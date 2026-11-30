"""LiteLLM setup shared by the LLM client and the embedder: prices and errors."""

import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import litellm
from pydantic import SecretStr

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import TransientError

litellm.telemetry = False
litellm.suppress_debug_info = True
# Our own errors say what failed; LiteLLM's can quote provider responses, and an
# authentication error may contain part of the key.
logging.getLogger("LiteLLM").setLevel(logging.CRITICAL)

NOT_BILLED = (
    litellm.exceptions.RateLimitError,
    litellm.exceptions.InternalServerError,
    litellm.exceptions.ServiceUnavailableError,
    litellm.exceptions.BadGatewayError,
)
"""Retryable answers from the provider: the request failed, so it isn't billed."""
MAYBE_BILLED = (litellm.exceptions.Timeout, litellm.exceptions.APIConnectionError)
"""Retryable, but the provider may have done (and billed) the work."""
HIDE_MESSAGE = (
    litellm.exceptions.AuthenticationError,
    litellm.exceptions.PermissionDeniedError,
)
MAX_ERROR_LENGTH = 500


@dataclass(frozen=True)
class ProviderFailure:
    error: TransientError | StepFailed
    billed: bool
    """False only when the provider definitely didn't bill the request."""


class FailedCall(Exception):
    """A failure that a client has already classified, with an error that's safe to
    show: no key, and no provider exception attached."""

    def __init__(
        self,
        error: TransientError | StepFailed,
        *,
        billed: bool,
        cost_usd: Decimal | None = None,
    ) -> None:
        """`cost_usd`: what the provider says the failed call cost, if it does."""
        super().__init__(str(error))
        self.failure = ProviderFailure(error, billed)
        self.cost_usd = cost_usd


def provider_failure(
    exc: Exception, model: str, *secrets: SecretStr
) -> ProviderFailure:
    """Translate a LiteLLM error: transient ones are retried by Temporal, the rest
    (bad request, bad key, unknown model) fail the step. No key ever gets through."""
    if isinstance(exc, FailedCall):
        return exc.failure
    summary = f"{model}: {type(exc).__name__}"
    if isinstance(exc, MAYBE_BILLED):
        return ProviderFailure(TransientError(summary), billed=True)
    if isinstance(exc, NOT_BILLED):
        return ProviderFailure(TransientError(summary), billed=False)
    if not isinstance(exc, HIDE_MESSAGE):
        message = str(exc)
        for secret in secrets:
            if secret:  # false when empty
                message = message.replace(secret.get_secret_value(), "[redacted]")
        summary += f": {message[:MAX_ERROR_LENGTH]}"
    rejected = isinstance(getattr(exc, "status_code", None), int)
    return ProviderFailure(StepFailed(summary), billed=not rejected)


def price_usd(
    model: str, input_tokens: int, output_tokens: int = 0, call_type: Any = "completion"
) -> Decimal:
    """Price of a call; raises if LiteLLM doesn't know the model's price."""
    cost_in, cost_out = litellm.cost_per_token(
        model=model,
        prompt_tokens=input_tokens,
        completion_tokens=output_tokens,
        call_type=call_type,
    )
    total = Decimal(str(cost_in)) + Decimal(str(cost_out))
    if total <= 0:
        raise ValueError(f"LiteLLM has no price for model {model!r}")
    return total


def max_tokens_in(*texts: str) -> int:
    """Upper bound of a text's token count: a token covers at least one byte."""
    return sum(len(text.encode()) for text in texts)

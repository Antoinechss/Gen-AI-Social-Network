"""Langfuse tracing of paid calls. Best effort: a tracing failure never breaks a call.

Only metadata is sent (persona, tier, step, model, tokens, cost), never prompts or
answers: they can contain human comments.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, Protocol
from uuid import UUID

from pydantic import SecretStr
from temporalio import activity

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CallInfo:
    kind: Literal["generation", "embedding"]
    persona_id: UUID
    persona: str
    """The persona's handle."""
    tier: str
    step: str
    model: str


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal | None
    """None when the price couldn't be computed."""


class CallTrace(Protocol):
    def succeed(self, usage: Usage) -> None: ...

    def fail(self, reason: str) -> None: ...


class Tracer(Protocol):
    def start(self, info: CallInfo) -> CallTrace: ...

    def shutdown(self) -> None:
        """Send what is still buffered (blocking)."""
        ...


def _safely[T](what: str, action: Callable[[], T]) -> T | None:
    try:
        return action()
    except Exception as exc:  # noqa: BLE001 - tracing must never break a run
        # The type only: messages from the SDK could quote its configuration.
        logger.warning("Langfuse tracing failed (%s): %s", what, type(exc).__name__)
        return None


def _session_id() -> str | None:
    """The workflow id when called from an activity: groups a run's calls."""
    return activity.info().workflow_id if activity.in_activity() else None


class _LangfuseTrace:
    def __init__(self, observation: Any | None) -> None:
        self._observation = observation

    def succeed(self, usage: Usage) -> None:
        cost = None if usage.cost_usd is None else {"total": float(usage.cost_usd)}
        self._end(
            usage_details={"input": usage.input_tokens, "output": usage.output_tokens},
            cost_details=cost,
        )

    def fail(self, reason: str) -> None:
        self._end(level="ERROR", status_message=reason)

    def _end(self, **update: Any) -> None:
        observation = self._observation
        if observation is None:
            return
        _safely("update", lambda: observation.update(**update))
        _safely("end", observation.end)


class LangfuseTracer:
    def __init__(self, client_factory: Callable[[], Any]) -> None:
        self._client = _safely("setup", client_factory)

    def start(self, info: CallInfo) -> CallTrace:
        return _LangfuseTrace(_safely("start", lambda: self._start(info)))

    def _start(self, info: CallInfo) -> Any | None:
        if self._client is None:
            return None
        from langfuse import propagate_attributes

        with propagate_attributes(
            user_id=info.persona,
            session_id=_session_id(),
            trace_name=info.step,
            tags=[info.tier, info.persona],
        ):
            return self._client.start_observation(
                name=info.step,
                as_type=info.kind,
                model=info.model,
                metadata={
                    "persona": info.persona,
                    "persona_id": str(info.persona_id),
                    "tier": info.tier,
                    "step": info.step,
                },
            )

    def shutdown(self) -> None:
        if self._client is not None:
            _safely("shutdown", self._client.shutdown)


def langfuse_tracer(
    *, public_key: SecretStr, secret_key: SecretStr, host: str
) -> LangfuseTracer:
    def client() -> Any:
        from langfuse import Langfuse

        return Langfuse(
            public_key=public_key.get_secret_value(),
            secret_key=secret_key.get_secret_value(),
            base_url=host,
        )

    return LangfuseTracer(client)

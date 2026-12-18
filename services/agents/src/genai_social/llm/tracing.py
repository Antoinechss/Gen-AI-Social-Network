"""Langfuse tracing of paid calls. Best effort: a tracing failure never breaks a call.

Only metadata is sent (persona, tier, step, model, tokens, cost) unless the call asks for
its content to be sent too (ADR 0025, GENAI_LANGFUSE_LOG_CONTENT): then the prompts and the
answer of an agent's call are, for the steps in CONTENT_STEPS only. Moderation calls never
ask: they are about people.
"""

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, Protocol
from uuid import UUID

from pydantic import SecretStr
from temporalio import activity

from genai_social.llm.prices import Units

logger = logging.getLogger(__name__)

CONTENT_STEPS = frozenset(
    {"DraftText", "FactCheck", "WriteSpec", "TextCritique", "MediaCritique"}
)
"""The only steps whose prompts and answers may be sent (ADR 0025): none of them is given
a person's comment. Plan is not one: it reads Reflect's output and memory made from
comments, and a deletion can't reach Langfuse. An allowlist, so a new step sends
metadata only until it is added here."""


@dataclass(frozen=True)
class CallInfo:
    kind: Literal["generation", "embedding"]
    persona_id: UUID | None
    persona: str
    """The persona's handle."""
    tier: str
    step: str
    model: str
    trace_id: str | None
    """From Tracer.trace_id. Known before the call, so its event can have it."""
    input: Any | None = None
    """The prompts, when the call's content is sent (never for moderation)."""


@dataclass(frozen=True)
class Usage:
    units: Units
    cost_usd: Decimal | None
    """None when unknown."""


class CallTrace(Protocol):
    def succeed(self, usage: Usage, output: Any | None = None) -> None: ...

    def fail(self, reason: str) -> None: ...


class Tracer(Protocol):
    def trace_id(self, call_id: UUID) -> str | None:
        """The trace id for a call; None if it won't be traced."""
        ...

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


def _usage_details(units: Units) -> dict[str, int]:
    """Langfuse's names for tokens, and whole numbers only."""
    names = {
        "tokens_in": "input",
        "tokens_out": "output",
        "cache_read": "input_cache_read",
        "cache_write": "input_cache_creation",
    }
    return {
        names.get(name, name): math.ceil(value)
        for name, value in units.as_json().items()
    }


class _LangfuseTrace:
    def __init__(self, observation: Any | None) -> None:
        self._observation = observation

    def succeed(self, usage: Usage, output: Any | None = None) -> None:
        cost = None if usage.cost_usd is None else {"total": float(usage.cost_usd)}
        extra = {} if output is None else {"output": output}
        self._end(
            usage_details=_usage_details(usage.units),
            cost_details=cost,
            **extra,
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

    def trace_id(self, call_id: UUID) -> str | None:
        return None if self._client is None else call_id.hex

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
                trace_context={"trace_id": info.trace_id} if info.trace_id else None,
                name=info.step,
                as_type=info.kind,
                model=info.model,
                **({} if info.input is None else {"input": info.input}),
                metadata={
                    "persona": info.persona,
                    "persona_id": None
                    if info.persona_id is None
                    else str(info.persona_id),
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

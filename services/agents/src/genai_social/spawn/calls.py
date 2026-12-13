"""Paid calls of a spawn run: the same budgets and ledger as everything else, with no
persona, and a line of cost for every step (the report's "cost per step")."""

from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from contextvars import ContextVar
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import SecretStr

from genai_social.llm.budget import Category, in_spawn
from genai_social.llm.gateway import FailedCall
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import Units
from genai_social.llm.tracing import Usage
from genai_social.spawn.run import CostLine


class SpawnsPaused(Exception):
    """The spawns switch is off: nothing more is paid for now. The phase stops where it
    is and goes on, with what it has saved, when the switch is on again."""


_STAGE: ContextVar[str] = ContextVar("spawn_stage", default="")
_SPAWN: ContextVar[UUID | None] = ContextVar("spawn_id", default=None)


class SpawnCalls(PaidCalls):
    """A candidate genial isn't in `agent.personas`, and the ledger's rows point at that
    table: its calls are made with no persona, like moderation's, under the global
    budget only (ADR 0034). `stage` says which pipeline step is paying."""

    @property
    def stage(self) -> str:
        """The pipeline step paying. Per task, so that steps made at the same time (the
        looks and the voices) each keep their own."""
        return _STAGE.get()

    @stage.setter
    def stage(self, value: str) -> None:
        _STAGE.set(value)

    @property
    def spawn_id(self) -> UUID | None:
        """The spawn paying (`spawn_uuid`): its calls are in the spawn pool, apart from the
        agents' budgets. Per task, like the stage."""
        return _SPAWN.get()

    @spawn_id.setter
    def spawn_id(self, value: UUID | None) -> None:
        _SPAWN.set(value)

    def __init__(
        self,
        *,
        paused: Callable[[], Awaitable[bool]] | None = None,
        **kwargs: Any,
    ) -> None:
        """`paused`: whether the spawns switch is off, asked before every paid call."""
        super().__init__(**kwargs)
        self.lines: list[CostLine] = []
        self.cap_usd: Decimal | None = None
        """This spawn's cap instead of the default: a remake's allowance raises it."""
        self._paused = paused

    async def run[R](
        self,
        *,
        category: Category,
        persona_id: UUID | None,
        tier: str | None,
        step: str,
        model: str,
        worst_case: Units,
        send: Callable[[], Awaitable[R]],
        usage_of: Callable[[R], Usage],
        worst_case_usd: Decimal = Decimal(0),
        secrets: tuple[SecretStr, ...] = (),
        call_id: UUID | None = None,
        count_highest: bool = False,
        trace_input: Any | None = None,
        trace_output_of: Callable[[R], Any] | None = None,
    ) -> R:
        if self._paused is not None and await self._paused():
            raise SpawnsPaused("the spawns switch is off")
        seen: list[Usage] = []
        failed: list[FailedCall] = []

        def captured(response: R) -> Usage:
            usage = usage_of(response)
            seen.append(usage)
            return usage

        async def sending() -> R:
            try:
                return await send()
            except FailedCall as exc:
                failed.append(exc)
                raise

        try:
            with (
                in_spawn(self.spawn_id, self.cap_usd)
                if self.spawn_id
                else nullcontext()
            ):
                result = await super().run(
                    category=category,
                    persona_id=None,
                    tier=tier,
                    step=step,
                    model=model,
                    worst_case=worst_case,
                    send=sending,
                    usage_of=captured,
                    worst_case_usd=worst_case_usd,
                    secrets=secrets,
                    call_id=call_id,
                    count_highest=count_highest,
                    trace_input=trace_input,
                    trace_output_of=trace_output_of,
                )
        except Exception:
            # A failed call that was billed is still a cost of the run.
            if failed and failed[-1].failure.billed:
                cost = failed[-1].cost_usd
                if cost is None:
                    cost = self._worst_case(model, worst_case, self._clock())
                self._line(step, model, cost)
            raise
        settlement = (
            self._price(model, seen[-1], self._clock(), count_highest) if seen else None
        )
        self._line(step, model, settlement.cost_usd if settlement else worst_case_usd)
        return result

    def _line(self, step: str, model: str, usd: Decimal) -> None:
        self.lines.append(CostLine(stage=self.stage, step=step, model=model, usd=usd))

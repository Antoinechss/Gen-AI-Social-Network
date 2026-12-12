"""Paid calls of a spawn run: the same budgets and ledger as everything else, with no
persona, and a line of cost for every step (the report's "cost per step")."""

from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import SecretStr

from genai_social.llm.budget import Category
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import Units
from genai_social.llm.tracing import Usage
from genai_social.spawn.run import CostLine


class SpawnCalls(PaidCalls):
    """A candidate genial isn't in `agent.personas`, and the ledger's rows point at that
    table: its calls are made with no persona, like moderation's, under the global
    budget only (ADR 0034). `stage` says which pipeline step is paying."""

    stage: str = ""
    lines: list[CostLine]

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
        seen: list[Usage] = []

        def captured(response: R) -> Usage:
            usage = usage_of(response)
            seen.append(usage)
            return usage

        result = await super().run(
            category=category,
            persona_id=None,
            tier=tier,
            step=step,
            model=model,
            worst_case=worst_case,
            send=send,
            usage_of=captured,
            worst_case_usd=worst_case_usd,
            secrets=secrets,
            call_id=call_id,
            count_highest=count_highest,
            trace_input=trace_input,
            trace_output_of=trace_output_of,
        )
        settlement = (
            self._price(model, seen[-1], self._clock(), count_highest) if seen else None
        )
        if not hasattr(self, "lines"):
            self.lines = []
        self.lines.append(
            CostLine(
                stage=self.stage,
                step=step,
                model=model,
                usd=settlement.cost_usd if settlement else worst_case_usd,
            )
        )
        return result

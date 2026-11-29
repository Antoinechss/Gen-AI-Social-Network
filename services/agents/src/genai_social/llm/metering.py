"""Runs every paid call: budget first, then the call, traced, then its real cost."""

import logging
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import SecretStr

from genai_social.agents.reasoning.ports import BudgetExceeded, PersonaRepository
from genai_social.llm.budget import SpendLedger, SpendRequest
from genai_social.llm.gateway import ProviderFailure, provider_failure
from genai_social.llm.tracing import CallInfo, Tracer, Usage

logger = logging.getLogger(__name__)


class PaidCalls:
    def __init__(
        self,
        *,
        ledger: SpendLedger,
        personas: PersonaRepository,
        tracer: Tracer,
        daily_budget_eur: Decimal,
        usd_to_eur: Decimal,
    ) -> None:
        self._ledger = ledger
        self._personas = personas
        self._tracer = tracer
        self._daily_budget_eur = daily_budget_eur
        self._usd_to_eur = usd_to_eur

    async def run[R](
        self,
        *,
        kind: Literal["generation", "embedding"],
        persona_id: UUID,
        tier: str,
        step: str,
        model: str,
        worst_case_usd: Decimal,
        send: Callable[[], Awaitable[R]],
        usage_of: Callable[[R], Usage],
        secrets: tuple[SecretStr, ...] = (),
    ) -> R:
        """Raises BudgetExceeded before sending anything if a limit would be passed,
        TransientError for failures worth retrying, StepFailed for the others."""
        # Current limits, not the snapshot a running workflow may carry.
        core = (await self._personas.get(persona_id)).core
        info = CallInfo(kind, persona_id, core.handle, tier, step, model)
        request = SpendRequest(
            persona_id=persona_id,
            step=step,
            model=model,
            amount_eur=worst_case_usd * self._usd_to_eur,
            persona_limit_eur=Decimal(str(core.daily_budget_eur)),
            global_limit_eur=self._daily_budget_eur,
        )
        try:
            reservation = await self._ledger.reserve(request)
        except BudgetExceeded as exc:
            logger.warning("@%s %s (%s) not sent: %s", core.handle, step, tier, exc)
            raise

        trace = self._tracer.start(info)
        failure: ProviderFailure | None = None
        try:
            response = await send()
        except Exception as exc:  # noqa: BLE001 - every failure is translated below
            failure = provider_failure(exc, model, *secrets)
            trace.fail(type(exc).__name__)
        except BaseException as exc:  # cancelled: may be billed, keep the reservation
            trace.fail(type(exc).__name__)
            raise
        if failure is not None:
            if not failure.billed:
                await self._settle(reservation, Decimal(0))
            # Raised outside the except block, so the provider's exception isn't even
            # attached as __context__: its message and frames can contain the key.
            raise failure.error

        usage = usage_of(response)
        trace.succeed(usage)
        if usage.cost_usd is None:
            logger.warning("no price for %s; keeping its worst case as spent", model)
        else:
            await self._settle(reservation, usage.cost_usd * self._usd_to_eur)
        return response

    async def _settle(self, reservation: UUID, amount_eur: Decimal) -> None:
        try:
            await self._ledger.settle(reservation, amount_eur)
        except Exception as exc:  # noqa: BLE001
            # Don't lose a paid answer: the worst case simply stays reserved.
            logger.warning("could not settle a reservation: %s", type(exc).__name__)

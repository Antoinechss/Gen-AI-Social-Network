"""Runs every paid call: budget first, then the call, traced, then its real cost.

Each call has one event in the cost ledger, with one call id. The event is written
before the call is sent, so even a crash can't hide a call that may be billed.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from pydantic import SecretStr
from temporalio import activity

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import BudgetExceeded, PersonaRepository
from genai_social.llm.budget import (
    NOT_BILLED,
    SPAWN_SCOPE,
    BudgetLimits,
    Category,
    CostLedger,
    CostReservation,
    Settlement,
)
from genai_social.llm.gate import SpendGate
from genai_social.llm.gateway import FailedCall, ProviderFailure, provider_failure
from genai_social.llm.prices import (
    ComputedCost,
    PriceBook,
    Units,
    UnknownPrice,
    is_mismatch,
    split_model,
)
from genai_social.llm.tracing import CallInfo, Tracer, Usage

logger = logging.getLogger(__name__)

NO_PERSONA = "moderation"
"""Where a persona's handle goes, for a call that is no agent's."""


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _current_run() -> tuple[str | None, str | None]:
    """(workflow id, run id) of the calling activity; None outside of one."""
    if not activity.in_activity():
        return None, None
    info = activity.info()
    return info.workflow_id, info.workflow_run_id


class PaidCalls:
    def __init__(
        self,
        *,
        ledger: CostLedger,
        prices: PriceBook,
        personas: PersonaRepository,
        tracer: Tracer,
        daily_budget_eur: Decimal,
        weekly_media_budget_eur: Decimal,
        usd_to_eur: Decimal,
        persona_daily_budget_eur: Decimal | None = None,
        clock: Callable[[], datetime] = _utcnow,
        gate: SpendGate | None = None,
        spawn_daily_usd: Decimal = Decimal(30),
        spawned_monthly_eur: Decimal = Decimal("0.50"),
        spawn_cap_usd: Decimal = Decimal(4),
    ) -> None:
        """`gate`: a command's spend gate (llm/gate.py): it logs every call and refuses
        the ones that would pass its cap. None for agents' workers."""
        self._gate = gate
        self._spawn_daily_usd = spawn_daily_usd
        self._spawned_monthly_eur = spawned_monthly_eur
        self._spawn_cap_usd = spawn_cap_usd
        self._ledger = ledger
        self._prices = prices
        self._personas = personas
        self._tracer = tracer
        self._daily_budget_eur = daily_budget_eur
        self._weekly_media_budget_eur = weekly_media_budget_eur
        self._usd_to_eur = usd_to_eur
        self._persona_daily = persona_daily_budget_eur
        """Every persona's daily cap, instead of its own daily_budget_eur."""
        self._clock = clock

    def check_price(self, model: str, units: Units) -> None:
        """For clients to fail at startup: raises UnknownPrice if prices.toml can't
        price these units of a model today."""
        self._prices.cost(model, units, self._clock())

    async def affords(
        self, persona_id: UUID, model: str, units: Units, *, margin_eur: Decimal
    ) -> bool:
        """Whether a media call of these units, and `margin_eur` of other calls after
        it, would fit every limit now. A forecast: the call itself still reserves."""
        ts = self._clock()
        scope = SPAWN_SCOPE.get()
        if scope is not None:  # a spawn's call: the spawn pool's limits only
            usd = self._worst_case(model, units, ts)
            spent = await self._ledger.spent(None, ts, scope.spawn_id)
            cap = scope.cap_usd or self._spawn_cap_usd
            margin_usd = margin_eur / self._usd_to_eur
            return (
                spent.spawn_today + usd + margin_usd <= self._spawn_daily_usd
                and spent.spawn_total + usd <= cap
            )
        core = (await self._personas.get(persona_id)).core
        cost = self._worst_case(model, units, ts) * self._usd_to_eur
        spent = await self._ledger.spent(persona_id, ts)
        persona = self._persona_daily or Decimal(str(core.daily_budget_eur))
        daily = (
            (spent.global_today, self._daily_budget_eur),
            (spent.persona_today, persona),
        )
        return (
            all(
                used * self._usd_to_eur + cost + margin_eur <= cap
                for used, cap in daily
            )
            and spent.media_this_week * self._usd_to_eur + cost
            <= self._weekly_media_budget_eur
        )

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
        """Raises BudgetExceeded before sending anything if a limit would be passed,
        TransientError for failures worth retrying, StepFailed for the others.

        `usage_of` returns the provider's reported cost, if it has one.
        `worst_case_usd` is another estimate of the worst case: the highest one counts.
        Each attempt is normally a new call, because it's billed again. A client whose
        provider deduplicates retries (e.g. a video job resumed by another attempt)
        passes the same `call_id` every time, so it's only counted once.
        `count_highest` counts the highest of our cost and the reported one, for
        providers whose reported cost isn't sure: an error there can't loosen a budget.
        `trace_input` and `trace_output_of` (the prompts, and the answer from the response)
        are sent to the tracer only when the caller gives them: never for a call about
        people (moderation).
        A failed call costs what `send` says (FailedCall); if it doesn't know, its worst
        case stays reserved, unless it definitely wasn't billed.
        """
        # Current limits, not the snapshot a running workflow may carry. A call that is no
        # agent's has only the global limits.
        core = (
            None if persona_id is None else (await self._personas.get(persona_id)).core
        )
        handle = core.handle if core else NO_PERSONA
        call_id = call_id or uuid4()
        ts = self._clock()
        estimate = self._worst_case(model, worst_case, ts)
        trace_id = self._tracer.trace_id(call_id)
        provider, model_name = split_model(model)
        workflow_id, run_id = _current_run()
        scope = SPAWN_SCOPE.get()
        reservation = CostReservation(
            call_id=call_id,
            ts=ts,
            category=category,
            provider=provider,
            model=model_name,
            tier=tier,
            persona_id=persona_id,
            workflow_id=workflow_id,
            run_id=run_id,
            step=step,
            worst_case_usd=max(estimate, worst_case_usd),
            langfuse_trace_id=trace_id,
            limits=BudgetLimits(
                global_daily_eur=self._daily_budget_eur,
                persona_daily_eur=(
                    self._persona_daily or Decimal(str(core.daily_budget_eur))
                    if core
                    else self._daily_budget_eur
                ),
                media_weekly_eur=self._weekly_media_budget_eur,
                usd_to_eur=self._usd_to_eur,
                spawn_daily_usd=self._spawn_daily_usd,
                spawned_monthly_eur=self._spawned_monthly_eur,
                spawn_cap_usd=(scope and scope.cap_usd) or self._spawn_cap_usd,
            ),
            spawn_id=scope.spawn_id if scope else None,
        )
        admitted = max(estimate, worst_case_usd)
        if self._gate is not None:
            self._gate.admit(model, 1, admitted)  # before anything is reserved or sent
        try:
            await self._ledger.reserve(reservation)
        except BudgetExceeded as exc:
            if self._gate is not None:
                self._gate.refund(admitted)
            logger.warning(
                "@%s %s (%s) not sent: %s", handle, step, tier or category, exc
            )
            raise

        trace = self._tracer.start(
            CallInfo(
                kind="embedding" if category == "embedding" else "generation",
                persona_id=persona_id,
                persona=handle,
                tier=tier or category,
                step=step,
                model=model,
                trace_id=trace_id,
                input=trace_input,
            )
        )
        failure: ProviderFailure | None = None
        failure_cost: Decimal | None = None
        try:
            response = await send()
        except Exception as exc:  # noqa: BLE001 - every failure is translated below
            failure = provider_failure(exc, model, *secrets)
            failure_cost = exc.cost_usd if isinstance(exc, FailedCall) else None
            trace.fail(type(exc).__name__)
        except BaseException as exc:  # cancelled: may be billed, keep the reservation
            trace.fail(type(exc).__name__)
            raise
        if failure is not None:
            if failure_cost is not None:
                known = self._price(model, Usage(Units(), failure_cost), ts)
                if known is not None:
                    await self._settle(call_id, known)
            elif not failure.billed:
                await self._settle(call_id, NOT_BILLED)
            # Raised outside the except block, so the provider's exception isn't even
            # attached as __context__: its message and frames can contain the key.
            raise failure.error

        usage = usage_of(response)
        settlement = self._price(model, usage, ts, count_highest)
        trace.succeed(
            Usage(usage.units, settlement.cost_usd if settlement else None),
            _safe_output(trace_output_of, response),
        )
        if settlement is None:
            logger.warning("no price for %s; keeping its worst case as spent", model)
        else:
            await self._settle(call_id, settlement)
        return response

    def _worst_case(self, model: str, units: Units, at: datetime) -> Decimal:
        try:
            return self._prices.cost(model, units, at).usd
        except UnknownPrice as exc:
            problem = str(exc)
        raise StepFailed(f"not sent: {problem}")

    def _price(
        self, model: str, usage: Usage, at: datetime, count_highest: bool = False
    ) -> Settlement | None:
        """None if the call can't be priced at all."""
        reported = usage.cost_usd
        computed: ComputedCost | None = None
        # A call that used nothing (e.g. missing usage) can't be trusted to be free.
        if usage.units != Units():
            try:
                computed = self._prices.cost(model, usage.units, at)
            except UnknownPrice as exc:  # never lose a paid answer
                logger.warning("%s", exc)
        if reported is None and computed is None:
            return None
        mismatch = (
            computed is not None
            and reported is not None
            and is_mismatch(computed.usd, reported)
        )
        if mismatch and computed is not None:
            logger.warning(
                "%s: reported cost $%s, but prices.toml gives $%s: check its prices",
                model,
                reported,
                computed.usd,
            )
        cost = reported if reported is not None else computed.usd if computed else None
        assert cost is not None  # one of them is set, checked above
        if count_highest and computed is not None:
            cost = max(cost, computed.usd)
        return Settlement(
            units=usage.units,
            cost_usd=cost,
            computed_usd=computed.usd if computed else None,
            reported_usd=reported,
            price_date=computed.price_date if computed else None,
            mismatch=mismatch,
        )

    async def _settle(self, call_id: UUID, settlement: Settlement) -> None:
        try:
            await self._ledger.settle(call_id, settlement)
        except Exception as exc:  # noqa: BLE001
            # Don't lose a paid answer: the worst case simply stays reserved.
            logger.warning("could not settle a call's cost: %s", type(exc).__name__)


def _safe_output[R](output_of: Callable[[R], Any] | None, response: R) -> Any | None:
    """What is sent as the call's output, if asked: a failure here never breaks a call."""
    if output_of is None:
        return None
    try:
        return output_of(response)
    except Exception:  # noqa: BLE001 - tracing is best effort
        return None

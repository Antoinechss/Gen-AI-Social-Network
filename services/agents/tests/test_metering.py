"""PaidCalls: one event per call, priced, whatever the kind of client."""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from temporalio.testing import ActivityEnvironment

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import BudgetExceeded
from genai_social.llm.budget import Category
from genai_social.llm.gateway import FailedCall
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import Price, PriceBook, Units
from genai_social.llm.tracing import Usage
from tests.fakes import FakeLedger, FakePersonas, FakeTracer
from tests.helpers import OTHER_CHARACTER

PID = OTHER_CHARACTER.core.id
NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)
PRICES = [
    Price(
        provider="acme",
        model="video",
        effective_from=date(2026, 11, 1),
        seconds=Decimal("0.05"),
    ),
    Price(
        provider="acme",
        model="video",
        effective_from=date(2026, 12, 1),
        seconds=Decimal("0.10"),
    ),
]


class Media:
    """Stands in for a future media client: it calls PaidCalls the same way."""

    def __init__(
        self,
        media_budget: str = "5",
        now: datetime = NOW,
        persona_budget: str | None = None,
    ) -> None:
        self.now = now
        self.ledger = FakeLedger()
        self.tracer = FakeTracer()
        self.sent = 0
        self.calls = PaidCalls(
            ledger=self.ledger,
            prices=PriceBook(PRICES),
            personas=FakePersonas(OTHER_CHARACTER),
            tracer=self.tracer,
            daily_budget_eur=Decimal(100),
            weekly_media_budget_eur=Decimal(media_budget),
            usd_to_eur=Decimal(1),
            persona_daily_budget_eur=(
                Decimal(persona_budget) if persona_budget else None
            ),
            clock=lambda: self.now,
        )

    async def generate(
        self,
        seconds: str = "5",
        *,
        used: Units | None = None,
        reported: str | None = None,
        model: str = "acme/video",
        worst_case_usd: str = "0",
        call_id: UUID | None = None,
        category: Category = "video",
    ) -> str:
        async def send() -> str:
            self.sent += 1
            return "media"

        units = Units(seconds=Decimal(seconds))
        return await self.calls.run(
            category=category,
            persona_id=PID,
            tier=None,
            step="Generate",
            model=model,
            worst_case=units,
            worst_case_usd=Decimal(worst_case_usd),
            send=send,
            usage_of=lambda _: Usage(
                units if used is None else used,
                None if reported is None else Decimal(reported),
            ),
            call_id=call_id,
        )


def test_a_media_call_is_recorded_like_any_other() -> None:
    media = Media()
    assert asyncio.run(media.generate()) == "media"
    [reservation] = media.ledger.reservations.values()
    assert (reservation.category, reservation.provider, reservation.model) == (
        "video",
        "acme",
        "video",
    )
    assert (reservation.ts, reservation.persona_id, reservation.tier) == (
        NOW,
        PID,
        None,
    )
    [settlement] = media.ledger.settlements.values()
    assert settlement.units.as_json() == {"seconds": 5.0}
    assert settlement.cost_usd == settlement.computed_usd == Decimal("0.25")
    assert settlement.reported_usd is None
    assert settlement.price_date == date(2026, 11, 1)
    [(info, usage)] = media.tracer.calls
    assert (info.kind, info.tier) == ("generation", "video")
    assert isinstance(usage, Usage) and usage.cost_usd == Decimal("0.25")


def test_each_call_uses_the_price_version_of_its_day() -> None:
    media = Media()
    asyncio.run(media.generate())
    media.now = datetime(2026, 12, 1, tzinfo=UTC)
    asyncio.run(media.generate())
    assert [(s.cost_usd, s.price_date) for s in media.ledger.settlements.values()] == [
        (Decimal("0.25"), date(2026, 11, 1)),
        (Decimal("0.5"), date(2026, 12, 1)),
    ]


@pytest.mark.parametrize(
    ("reported", "mismatch"), [("0.26", False), ("0.27", True), ("0.2", True)]
)
def test_the_reported_cost_counts_and_ours_is_kept_to_compare(
    reported: str, mismatch: bool, caplog: pytest.LogCaptureFixture
) -> None:
    media = Media()
    with caplog.at_level(logging.WARNING):
        asyncio.run(media.generate(reported=reported))
    [settlement] = media.ledger.settlements.values()
    assert settlement.cost_usd == settlement.reported_usd == Decimal(reported)
    assert settlement.computed_usd == Decimal("0.25")
    assert settlement.mismatch is mismatch
    assert ("check its prices" in caplog.text) is mismatch


def test_an_answer_that_cannot_be_priced_keeps_its_worst_case() -> None:
    for used in (Units(images=1), Units()):  # no price for images; nothing reported
        media = Media()
        assert asyncio.run(media.generate(used=used)) == "media"
        assert media.ledger.settlements == {}
        assert media.ledger.total == Decimal("0.25")


def test_a_reported_cost_is_enough_when_ours_is_missing() -> None:
    media = Media()
    asyncio.run(media.generate(used=Units(images=1), reported="0.3"))
    [settlement] = media.ledger.settlements.values()
    assert settlement.cost_usd == Decimal("0.3")
    assert settlement.computed_usd is settlement.price_date is None
    assert not settlement.mismatch


def test_the_highest_worst_case_is_reserved() -> None:
    for other, expected in (("0.1", "0.25"), ("0.9", "0.9")):
        media = Media()
        asyncio.run(media.generate(worst_case_usd=other))
        [reservation] = media.ledger.reservations.values()
        assert reservation.worst_case_usd == Decimal(expected)


def test_calls_without_a_price_are_never_sent() -> None:
    media = Media()
    with pytest.raises(StepFailed, match="not sent: .*no price for acme/unknown"):
        asyncio.run(media.generate(model="acme/unknown"))
    assert media.sent == 0 and media.ledger.reservations == {}


def test_media_is_not_sent_over_the_weekly_media_budget() -> None:
    media = Media(media_budget="0.4")
    asyncio.run(media.generate())
    for category in ("image", "video"):
        with pytest.raises(BudgetExceeded, match="weekly media budget"):
            asyncio.run(media.generate(category=category))
    assert media.sent == 1
    media.now = datetime(2026, 11, 30, tzinfo=UTC)  # Monday
    asyncio.run(media.generate())
    assert media.sent == 2


def test_every_call_is_a_new_event_unless_it_keeps_its_call_id() -> None:
    media = Media()
    call_id = uuid4()
    for _ in range(2):
        asyncio.run(media.generate())
        asyncio.run(media.generate(call_id=call_id))  # e.g. resumed by a retry
    assert media.sent == 4
    assert len(media.ledger.reservations) == len(media.ledger.settlements) == 3
    assert media.ledger.total == Decimal("0.75")


def test_calls_made_in_an_activity_are_linked_to_its_run() -> None:
    media = Media()
    env = ActivityEnvironment()
    run: Callable[[], object] = media.generate
    asyncio.run(env.run(run))  # type: ignore[arg-type]
    asyncio.run(media.generate())
    inside, outside = media.ledger.reservations.values()
    assert (inside.workflow_id, inside.run_id) == (
        env.info.workflow_id,
        env.info.workflow_run_id,
    )
    assert outside.workflow_id is outside.run_id is None


# --- Failures that the client classified ---


@pytest.mark.parametrize(
    ("billed", "cost", "settled", "counted"),
    [
        (False, None, True, "0"),
        (True, None, False, "0.25"),  # unknown: the worst case
        (True, "0.10", True, "0.10"),
        (False, "0", True, "0"),
    ],
)
def test_a_failed_call_is_recorded_with_its_cost(
    billed: bool, cost: str | None, settled: bool, counted: str
) -> None:
    media = Media()
    failure = FailedCall(
        StepFailed("moderated"),
        billed=billed,
        cost_usd=None if cost is None else Decimal(cost),
    )

    async def send() -> str:
        raise failure

    run = media.calls.run(
        category="video",
        persona_id=PID,
        tier=None,
        step="Generate",
        model="acme/video",
        worst_case=Units(seconds=Decimal(5)),
        send=send,
        usage_of=lambda _: Usage(Units(), None),
    )
    with pytest.raises(StepFailed, match="moderated") as raised:
        asyncio.run(run)
    assert raised.value.__context__ is None
    assert bool(media.ledger.settlements) is settled
    assert media.ledger.total == Decimal(counted)


@pytest.mark.parametrize(("override", "cap"), [(None, "1.5"), ("6", "6")])
def test_the_persona_cap_setting_overrides_the_personas_own(
    override: str | None, cap: str
) -> None:
    media = Media(persona_budget=override)
    asyncio.run(media.generate())
    [reservation] = media.ledger.reservations.values()
    assert reservation.limits.persona_daily_eur == Decimal(cap)
    assert OTHER_CHARACTER.core.daily_budget_eur == 1.5

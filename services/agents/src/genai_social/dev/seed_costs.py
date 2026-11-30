"""Demo data for the admin tool's Costs page: 30 days of made-up costs.

Usage: uv run python -m genai_social.dev.seed_costs [--clear]   (after dev.seed)

Every event is flagged as demo: it's only shown at /costs?demo=1, and never counts
towards budgets or real totals. Running it again replaces the demo events; --clear
only deletes them. Real events are never touched.
"""

import argparse
import asyncio
import sys
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from random import Random
from typing import Any

from sqlalchemy import delete

from genai_social.db.agent_tables import CostEventRow
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.dev.seed import PERSONAS, seed_id
from genai_social.llm.budget import Category
from genai_social.llm.prices import PriceBook, Units, load_price_book, split_model
from genai_social.settings import get_settings

DAYS = 30
FRONTIER = "anthropic/claude-sonnet-5-5"
SMALL = "anthropic/claude-haiku-5-5"
EMBEDDING = "openai/text-embedding-3-small"
OUTCOMES = ("published",) * 6 + ("rejected", "rejected", "dropped", "failed")

# Not real providers or prices: no media provider has been chosen yet.
IMAGE, IMAGE_USD = "demo/image-model", Decimal("0.04")
VIDEO, VIDEO_USD_PER_S = "demo/video-model", Decimal("0.05")


class _Demo:
    def __init__(self, now: datetime, prices: PriceBook) -> None:
        self._now = now
        self._prices = prices
        self._random = Random(7)  # the same data every time
        self._count = 0

    def events(self) -> Iterator[dict[str, Any]]:
        for age in range(DAYS):
            start = self._now - timedelta(days=age, hours=1)
            for persona in PERSONAS:
                core = persona.core
                label = f"{core.handle}-{age}"
                for n in range(self._random.randint(0, 2)):
                    yield from self._post(core.id, f"demo-post-{label}-{n}", start)
                yield self._llm(
                    core.id, f"demo-reflect-{label}", start, "DailyReflection", "mid"
                )
                for _ in range(self._random.randint(0, 3)):
                    yield self._llm(
                        core.id, f"demo-engage-{label}", start, "DraftReplies", "cheap"
                    )

    def _post(
        self, persona_id: Any, run: str, start: datetime
    ) -> Iterator[dict[str, Any]]:
        outcome = self._random.choice(OUTCOMES)
        steps = ["Reflect", "Plan", "BuildSpec"]
        if outcome != "dropped":
            steps.append("Critique")
        for step in steps:
            yield self._llm(persona_id, run, start, step, "frontier", outcome)
        tokens = Units(tokens_in=self._random.randint(10, 60))
        cost = self._prices.cost(EMBEDDING, tokens, self._now).usd
        yield self._event(
            persona_id, run, start, "Embed", "embedding", EMBEDDING, tokens, cost,
            outcome=outcome,
        )  # fmt: skip
        if outcome == "dropped":
            return
        if self._random.random() < 0.3:
            units = Units(seconds=Decimal(self._random.choice((5, 10))))
            cost = units.seconds * VIDEO_USD_PER_S
            yield self._event(
                persona_id, run, start, "Generate", "video", VIDEO, units, cost,
                outcome=outcome,
            )  # fmt: skip
        else:
            yield self._event(
                persona_id, run, start, "Generate", "image", IMAGE, Units(images=1),
                IMAGE_USD, outcome=outcome,
            )  # fmt: skip

    def _llm(
        self,
        persona_id: Any,
        run: str,
        start: datetime,
        step: str,
        tier: str,
        outcome: str | None = None,
    ) -> dict[str, Any]:
        model = FRONTIER if tier == "frontier" else SMALL
        units = Units(self._random.randint(1500, 6000), self._random.randint(300, 2500))
        cost = self._prices.cost(model, units, self._now).usd
        # Now and then, a reported cost that doesn't match, to show the warning.
        mismatch = tier == "cheap" and self._random.random() < 0.05
        return self._event(
            persona_id, run, start, step, "llm", model, units, cost,
            tier=tier, outcome=outcome,
            reported=cost * Decimal("1.2") if mismatch else cost, mismatch=mismatch,
        )  # fmt: skip

    def _event(
        self,
        persona_id: Any,
        run: str,
        start: datetime,
        step: str,
        category: Category,
        model: str,
        units: Units,
        cost: Decimal,
        *,
        tier: str | None = None,
        outcome: str | None = None,
        reported: Decimal | None = None,
        mismatch: bool = False,
    ) -> dict[str, Any]:
        self._count += 1
        provider, name = split_model(model)
        ts = start + timedelta(seconds=self._count % 3000)
        return {
            "id": seed_id(f"cost/{self._count}"),
            "ts": ts,
            "category": category,
            "provider": provider,
            "model": name,
            "tier": tier,
            "persona_id": persona_id,
            "workflow_id": run,
            "run_id": str(seed_id(f"run/{run}")),
            "step": step,
            "units": units.as_json(),
            "cost_usd": cost if reported is None else reported,
            "computed_usd": cost,
            "reported_usd": reported,
            "mismatch": mismatch,
            "settled_at": ts,
            "outcome": outcome,
            "demo": True,
        }


async def clear(sessions: Sessions) -> None:
    async with sessions.begin() as session:
        await session.execute(delete(CostEventRow).where(CostEventRow.demo.is_(True)))


async def seed_costs(sessions: Sessions, now: datetime | None = None) -> int:
    """Replace the demo events; returns how many there are now."""
    demo = _Demo(now or datetime.now(UTC), load_price_book())
    rows = [CostEventRow(**event) for event in demo.events()]
    async with sessions.begin() as session:
        await session.execute(delete(CostEventRow).where(CostEventRow.demo.is_(True)))
        session.add_all(rows)
    return len(rows)


async def main(argv: Sequence[str]) -> None:
    parser = argparse.ArgumentParser(prog="seed_costs", description=__doc__)
    parser.add_argument("--clear", action="store_true", help="only delete demo events")
    args = parser.parse_args(argv)
    engine = create_engine(get_settings().database_url)
    try:
        sessions = create_sessions(engine)
        if args.clear:
            await clear(sessions)
            print("deleted the demo cost events")
        else:
            print(f"added {await seed_costs(sessions)} demo cost events")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))

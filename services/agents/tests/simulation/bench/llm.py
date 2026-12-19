"""The bench's LLMs and its costs, split into the engine's, the crowd's and the judge's.

A dry run uses the canned model and records every call, to estimate a real run. A real
run uses the agents' client behind one spend gate (tests/simulation/lab_llm.py)."""

from collections.abc import Mapping, Sequence
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel

from genai_social.agents.llm_models import load_llm_model_map
from genai_social.agents.reasoning.ports import LLMTier, MediaImage
from genai_social.agents.schemas.persona import Persona
from genai_social.llm.prices import Units, load_price_book
from tests.simulation.bench.caching import Prompted
from tests.simulation.bench.crowd_llm import CROWD_STEP, CrowdLine
from tests.simulation.bench.judge import (
    COLD_STEP,
    JUDGE_STEP,
    POSTS_KEY,
    SEASON_STEP,
    ColdAnswer,
    FeedAnswer,
    FeedPost,
    JudgeAnswer,
)
from tests.simulation.bench.record import CostLine
from tests.simulation.bench.seasons import (
    COUNT_KEY,
    RICHNESS_STEP,
    Richness,
    RichnessAnswer,
)
from tests.simulation.lab_llm import (
    CHARS_PER_TOKEN,
    OUTPUT_TOKENS,
    PROMPT_OVERHEAD_TOKENS,
    Call,
    LabLedger,
    RecordingLLM,
)
from tests.simulation.world import SimClock

CHARACTER_STEP = "SpawnExpand"


def category(step: str) -> str:
    if step == CROWD_STEP:
        return "crowd"
    if step in (JUDGE_STEP, COLD_STEP, SEASON_STEP, RICHNESS_STEP):
        return "judge"
    if step == CHARACTER_STEP:
        return "characters"
    return "engine"


class BenchRecordingLLM(RecordingLLM):
    """The lab's recording LLM, with canned answers for the crowd and the judge."""

    def __init__(self) -> None:
        super().__init__()
        self.clock: SimClock | None = None
        """The run's clock, for the cache's 5 minutes (caching.py)."""
        self.prompted: list[Prompted] = []
        self.answers: dict[type[BaseModel], BaseModel] = {
            JudgeAnswer: JudgeAnswer(
                want_next=3,
                same_person=5,
                wait_next=3,
                something_changes=False,
                open_loop=False,
                why="A canned verdict.",
                knows_returning=(),
            ),
            ColdAnswer: ColdAnswer(what_happens="A canned scene.", lost="", score=3),
        }

    async def generate[T: BaseModel](
        self,
        *,
        persona: Persona,
        step: str,
        tier: LLMTier,
        system: str,
        prompt: str,
        output_type: type[T],
        validation_context: Mapping[str, object] | None = None,
        images: Sequence[MediaImage] = (),
    ) -> T:
        if self.clock is not None:
            self.prompted.append(
                Prompted(
                    tier,
                    persona.core.llm_profile,
                    step,
                    persona.core.handle,
                    system,
                    len(prompt),
                    self.clock.now,
                )
            )
        return await super().generate(
            persona=persona,
            step=step,
            tier=tier,
            system=system,
            prompt=prompt,
            output_type=output_type,
            validation_context=validation_context,
            images=images,
        )

    async def generate_for[T: BaseModel](
        self,
        *,
        persona_id: UUID | None,
        profile: str,
        step: str,
        tier: LLMTier,
        system: str,
        prompt: str,
        output_type: type[T],
        validation_context: Mapping[str, object] | None = None,
        images: Sequence[MediaImage] = (),
    ) -> T:
        if output_type is CrowdLine:
            self.recorded.append(Call(step, tier, profile, len(system) + len(prompt)))
            n = sum(1 for c in self.recorded if c.step == CROWD_STEP)
            return output_type.model_validate(
                {"text": f"A comment from the crowd ({n})."}
            )
        if output_type is FeedAnswer:
            self.recorded.append(Call(step, tier, profile, len(system) + len(prompt)))
            count = int(str((validation_context or {}).get(POSTS_KEY, 0)))
            feed = FeedAnswer(
                main_arc="",
                own=1,
                boldness=1,
                posts=tuple(
                    FeedPost(
                        number=n,
                        about=f"thing {n}",
                        event="other",
                        follows=False,
                        detour=False,
                    )
                    for n in range(1, count + 1)
                ),
                returning=(),
                characters=(),
                arcs=0,
                twists=0,
                continuity=1,
                why="A canned verdict.",
            )
            return output_type.model_validate(feed.model_dump())
        if output_type is RichnessAnswer:
            self.recorded.append(Call(step, tier, profile, len(system) + len(prompt)))
            count = int(str((validation_context or {}).get(COUNT_KEY, 0)))
            plans = tuple(
                Richness(
                    number=n,
                    ambition=3,
                    stakes=3,
                    own=3,
                    people=3,
                    turns=3,
                    boldness=3,
                    same_as=(),
                    why="A canned verdict.",
                )
                for n in range(1, count + 1)
            )
            return output_type.model_validate(
                {"plans": [p.model_dump() for p in plans]}
            )
        canned = self.answers.get(output_type)
        if canned is not None:
            self.recorded.append(Call(step, tier, profile, len(system) + len(prompt)))
            return output_type.model_validate(canned.model_dump())
        return await super().generate_for(
            persona_id=persona_id,
            profile=profile,
            step=step,
            tier=tier,
            system=system,
            prompt=prompt,
            output_type=output_type,
            validation_context=validation_context,
            images=images,
        )


def estimated(calls: Sequence[Call], clock: SimClock) -> list[CostLine]:
    """What these calls would cost on the real models, per category and model."""
    models, prices = load_llm_model_map(), load_price_book()
    found: dict[tuple[str, str], tuple[int, Decimal]] = {}
    for call in calls:
        tier: LLMTier = call.tier  # type: ignore[assignment]
        spec = models.spec_for(call.profile, tier, call.step)
        units = Units(
            int(call.chars / CHARS_PER_TOKEN) + PROMPT_OVERHEAD_TOKENS,
            min(OUTPUT_TOKENS[call.tier], spec.max_output_tokens),
        )
        key = (category(call.step), spec.model)
        count, usd = found.get(key, (0, Decimal(0)))
        found[key] = (count + 1, usd + prices.cost(spec.model, units, clock()).usd)
    return [
        CostLine(category=c, model=m, calls=n, usd=float(usd))
        for (c, m), (n, usd) in sorted(found.items())
    ]


def spent(ledger: LabLedger) -> list[CostLine]:
    """What a real run spent, per category and model, from its ledger."""
    found: dict[tuple[str, str], tuple[int, Decimal]] = {}
    for call_id, reservation in ledger.reservations.items():
        key = (category(reservation.step), reservation.model)
        count, usd = found.get(key, (0, Decimal(0)))
        found[key] = (count + 1, usd + ledger.cost(call_id))
    return [
        CostLine(category=c, model=m, calls=n, usd=float(usd))
        for (c, m), (n, usd) in sorted(found.items())
    ]


def total(lines: Sequence[CostLine], category_: str | None = None) -> float:
    return sum(
        line.usd for line in lines if category_ is None or line.category == category_
    )

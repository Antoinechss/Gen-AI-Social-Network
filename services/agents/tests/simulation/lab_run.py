"""One genial's lab run: the simulation, keeping what each day did to its comments,
posts, memory and story."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from temporalio.client import WorkflowFailureError

from genai_social.agents.reasoning.ports import LLMClient
from genai_social.agents.schemas.engagement import DailyReflection
from genai_social.agents.schemas.memory import (
    AudienceSignal,
    CanonFact,
    DaySummary,
    DecisionRecord,
    MemoryEvent,
    Relationship,
    StoryState,
)
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.models import EngagementResult, PostStatus
from tests.simulation.lab_scenario import LabScenario, NudgeLine, scripted
from tests.simulation.lab_world import LabEntitlements, LabNudge, LabNudges
from tests.simulation.runner import Simulation
from tests.simulation.world import SimClock, SimPost

POST_WAIT_S = 900.0


@dataclass
class PostRun:
    day: int
    hour: int
    format: str
    outcome: str
    reason: str | None
    post: SimPost | None
    nudges: list[str] = field(default_factory=list)
    """The nudges this post took."""


@dataclass
class Day:
    events: list[MemoryEvent] = field(default_factory=list)
    canon: list[CanonFact] = field(default_factory=list)
    people: list[Relationship] = field(default_factory=list)
    signals: list[AudienceSignal] = field(default_factory=list)
    summaries: list[DaySummary] = field(default_factory=list)
    reflections: list[DailyReflection] = field(default_factory=list)
    checks: list[DecisionRecord] = field(default_factory=list)
    """Checks that failed something."""
    story: StoryState | None = None
    """The story at the end of the day."""


class LabSimulation(Simulation):
    def __init__(
        self,
        persona: Persona,
        lab: LabScenario,
        *,
        llm: LLMClient,
        progress: bool = False,
        over_cap: Callable[[], bool] = lambda: False,
    ) -> None:
        clock = SimClock()
        self.lab = lab
        self.persona = persona
        self.over_cap = over_cap
        self.nudges = LabNudges(clock)
        self.nudge_lines: list[tuple[NudgeLine, LabNudge]] = []
        self._followed: set[UUID] = set()
        self.posts_log: list[PostRun] = []
        self.ticks: list[EngagementResult] = []
        self.failures: list[str] = []
        self.days: list[Day] = []
        self._seen: set[object] = set()
        entitlements = LabEntitlements(lab.formats)
        super().__init__(
            [persona],
            lab.for_persona(persona.core.handle),
            progress,
            llm=llm,
            nudges=self.nudges,
            entitlements=entitlements.port,
            clock=clock,
            post_wait_s=POST_WAIT_S,
        )

    # --- Hooks ---

    async def day(self, day: int) -> None:
        if self.over_cap():
            return
        if not self.nudge_lines:  # the clock's origin is only known once it runs
            for line in self.lab.nudges:
                when = self.at(line.day - 1, line.hour)
                self.nudge_lines.append((line, self.nudges.add(line.text, when)))
        await super().day(day)
        self.days.append(self._new_today())

    def posted(
        self,
        persona: Persona,
        day: int,
        slot: int,
        post: SimPost | None,
        status: PostStatus,
    ) -> None:
        spent = [
            n
            for n in self.nudges.nudges
            if n.used_at is not None and n.hint.id not in self._followed
        ]
        self._followed.update(n.hint.id for n in spent)
        taken = [n.hint.text for n in spent]
        self.posts_log.append(
            PostRun(
                day,
                self.lab.post_hours[slot],
                self.lab.formats[slot],
                status.outcome,
                status.reason,
                post,
                taken,
            )
        )

    def engaged(
        self, persona: Persona, day: int, hour: int, result: EngagementResult
    ) -> None:
        self.ticks.append(result)

    async def engage(self, persona: Persona, day: int, hour: int) -> None:
        try:
            await super().engage(persona, day, hour)
        except WorkflowFailureError as exc:
            self.failures.append(f"day {day + 1} {hour}:00 replies failed: {_why(exc)}")

    async def reflect(self, persona: Persona, day: int) -> None:
        try:
            await super().reflect(persona, day)
        except WorkflowFailureError as exc:
            self.failures.append(f"day {day + 1} reflection failed: {_why(exc)}")

    # --- What a day added ---

    def _new(self, key: object) -> bool:
        if key in self._seen:
            return False
        self._seen.add(key)
        return True

    def _new_today(self) -> Day:
        pid: UUID = self.persona.core.id
        story = self.story
        day = Day()
        day.events = sorted(
            (
                e
                for owner, e, _ in story.events.values()
                if owner == pid and self._new(e.event_id)
            ),
            key=_at,
        )
        day.canon = [
            f
            for owner, f, _ in story.facts.values()
            if owner == pid and self._new(f.fact_id)
        ]
        day.people = [
            r
            for owner, r in story.relations.values()
            if owner == pid and self._new((r.relationship_id, r.relation, r.summary))
        ]
        day.signals = [
            s
            for owner, s in story.signals.values()
            if owner == pid and self._new(s.signal_id)
        ]
        day.summaries = [
            d
            for (owner, when), d in story.day_rows.items()
            if owner == pid and self._new(("day", when, d.text))
        ]
        day.reflections = [
            r
            for at, r in self.memories.reflections(pid)
            if self._new(("reflection", at))
        ]
        day.checks = [
            record
            for n, record in enumerate(story.trace)
            if record.persona_id == pid
            and record.output.get("result") == "failed"
            and self._new(("check", n))
        ]
        versions = story.stories.get(pid, [])
        day.story = versions[-1].state if versions else None
        return day


def _at(event: MemoryEvent) -> datetime:
    return event.at


def _why(exc: WorkflowFailureError) -> str:
    cause: BaseException = exc
    while getattr(cause, "cause", None) is not None:
        cause = cause.cause  # type: ignore[attr-defined]
    return str(cause)


def comment_ids(sim: LabSimulation) -> dict[int, UUID]:
    """The platform's id of each scripted comment that was posted, by its line."""
    by_comment = {made: comment_id for comment_id, made in sim.written.items()}
    handle = sim.persona.core.handle
    return {
        n: by_comment[key]
        for n, line in enumerate(sim.lab.comments)
        if (key := scripted(handle, line)) in by_comment
    }

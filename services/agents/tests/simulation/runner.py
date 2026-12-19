"""Run a scenario: each simulated day, one post per persona (reviewed by a scripted
admin), the engagement loop at fixed hours with the day's scripted comments, and the
daily reflection."""

import sys
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from temporalio.client import Client, WorkflowFailureError
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from genai_social.agents.media_limits import load_video_limits
from genai_social.agents.reasoning.ports import (
    CostTagger,
    Entitlements,
    LLMClient,
    Nudges,
    PipelineDeps,
)
from genai_social.agents.schemas.loop import EngagementConfig
from genai_social.agents.schemas.memory import NewRelationship
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.activities import PostingActivities
from genai_social.agents.workflows.cost_activities import CostActivities
from genai_social.agents.workflows.engagement_activities import EngagementActivities
from genai_social.agents.workflows.engagement_workflow import EngagementWorkflow
from genai_social.agents.workflows.metrics_activities import MetricsActivities
from genai_social.agents.workflows.models import (
    EngagementResult,
    PostStatus,
    ReviewDecision,
)
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.agents.workflows.reflection_activities import ReflectionActivities
from genai_social.agents.workflows.reflection_workflow import ReflectionWorkflow
from genai_social.agents.workflows.worker import WORKFLOWS
from genai_social.fakes.llm import CannedLLM
from genai_social.fakes.media import PlaceholderMedia
from genai_social.fakes.story import InMemoryStoryStore
from genai_social.fakes.video_days import InMemoryVideoDays
from genai_social.fakes.web import CannedPages
from genai_social.media.publishing import NoPublicMedia
from tests.fakes import FakeCosts, FakePersonas
from tests.simulation.report import PersonaReport, PostReport, SimReport
from tests.simulation.scenario import (
    REFLECTION_HOUR,
    Scenario,
    ScriptedComment,
)
from tests.simulation.world import Memories, SimClock, SimPlatform, SimPost
from tests.timing import wait_until

DONE = {"awaiting_review", "dropped", "failed", "approved", "rejected"}


class Simulation:
    def __init__(
        self,
        personas: list[Persona],
        scenario: Scenario,
        progress: bool = False,
        *,
        llm: LLMClient | None = None,
        nudges: Nudges | None = None,
        entitlements: Entitlements | None = None,
        clock: SimClock | None = None,
        post_wait_s: float = 30,
        costs: CostTagger | None = None,
    ) -> None:
        """The keyword arguments are the lab's (tests/simulation/lab.py): another LLM,
        scripted nudges and entitlements, and longer waits for a real model."""
        self.progress = progress
        self.post_wait_s = post_wait_s
        self.written: dict[UUID, ScriptedComment] = {}
        """Which scripted comment each comment on the platform is."""
        self.started = time.monotonic()
        self.personas = personas
        self.scenario = scenario
        self.clock = clock or SimClock()
        self.platform = SimPlatform(self.clock)
        self.platform.handles = {p.core.id: p.core.handle for p in personas}
        self.memories = Memories(self.clock)
        self.llm = llm or CannedLLM()
        self.story = InMemoryStoryStore(clock=self.clock)
        self.video_days = InMemoryVideoDays()
        self.deps = PipelineDeps(
            llm=self.llm,
            media=PlaceholderMedia(),
            memory=self.memories.port,
            platform=self.platform,
            personas=FakePersonas(*personas),
            costs=costs or FakeCosts(),
            pages=CannedPages(),
            video_limits=load_video_limits(),
            public_media=NoPublicMedia(),
            story=self.story,
            video_days=self.video_days,
            clock=self.clock,
            nudges=nudges,
            entitlements=entitlements,
        )
        self.reports = {p.core.handle: PersonaReport(p.core.handle) for p in personas}
        self.inserted: set[tuple[str, ScriptedComment]] = set()
        self.env: WorkflowEnvironment
        self.client: Client
        self.queue = f"simulation-{uuid4()}"
        self.origin = self.clock.now

    # --- Time ---

    def note(self, text: str) -> None:
        if self.progress:
            print(f"[{time.monotonic() - self.started:6.1f}s] {text}", file=sys.stderr)

    async def goto(self, when: datetime) -> None:
        """Move the Temporal server's time, and the world's, to `when`."""
        now = await self.env.get_current_time()
        self.note(f"going to {when:%Y-%m-%d %H:%M}")
        if when > now:
            # Automatic skipping is off (see run), so this is the only thing that
            # moves the server's clock.
            await self.env.sleep(when - now)
        self.clock.now = max(when, await self.env.get_current_time())

    def at(self, day: int, hour: int) -> datetime:
        return self.origin + timedelta(days=day, hours=hour - self.origin.hour)

    def worker(self) -> Worker:
        return Worker(
            self.client,
            task_queue=self.queue,
            workflows=WORKFLOWS,
            activities=[
                *PostingActivities(self.deps).all(),
                *EngagementActivities(self.deps).all(),
                *ReflectionActivities(self.deps).all(),
                *MetricsActivities(self.deps).all(),
                *CostActivities(self.deps).all(),
            ],
        )

    async def introduce_everyone(self) -> None:
        """Genials only comment on genials they know (ADR 0031): here they have met."""
        for me in self.personas:
            for other in self.personas:
                if me is not other:
                    await self.story.save_relationship(
                        me.core.id,
                        NewRelationship(
                            kind="agent",
                            key=other.core.handle,
                            relation="acquaintance",
                            strength=0.1,
                        ),
                        "simulation",
                    )

    # --- One day ---

    async def run(self) -> SimReport:
        self.env = await WorkflowEnvironment.start_time_skipping(
            data_converter=pydantic_data_converter
        )
        async with self.env:
            self.client = self.env.client
            now = await self.env.get_current_time()
            tomorrow = (now + timedelta(days=1)).astimezone(UTC)
            self.origin = tomorrow.replace(hour=8, minute=0, second=0, microsecond=0)
            # With automatic skipping, the server jumps years ahead whenever the client
            # waits for a workflow that is only busy running an activity.
            await self.introduce_everyone()
            with self.env.auto_time_skipping_disabled():
                async with self.worker():
                    for day in range(self.scenario.days):
                        await self.day(day)
        self.collect_memory()
        calls: dict[str, int] = {}
        for output_type, _ in getattr(self.llm, "calls", ()):
            calls[output_type.__name__] = calls.get(output_type.__name__, 0) + 1
        return SimReport(self.scenario.days, list(self.reports.values()), calls)

    def collect_memory(self) -> None:
        """What the layered memory holds at the end, per persona."""
        for persona in self.personas:
            report = self.reports[persona.core.handle]
            for owner, event, _ in self.story.events.values():
                if owner == persona.core.id:
                    report.events[event.kind] = report.events.get(event.kind, 0) + 1
            versions = self.story.stories.get(persona.core.id, [])
            if versions:
                state = versions[-1].state
                report.arcs = [
                    f"{a.title} (closed {a.closed_on})" for a in state.arc_history
                ] + (
                    [f"{state.main_arc.title} ({state.main_arc.stage})"]
                    if state.main_arc
                    else []
                )
                report.outline = [o.idea for o in state.outline]
            report.signals = [
                s.theme for o, s in self.story.signals.values() if o == persona.core.id
            ]
            report.day_summaries = sum(
                1 for key in self.story.day_rows if key[0] == persona.core.id
            )
            report.chapters = sum(
                1 for key in self.story.chapters if key[0] == persona.core.id
            )
            handle = persona.core.handle
            report.banter = sum(
                1
                for c in self.platform.comments
                if c.author_is_agent
                and c.author_handle == handle
                and c.parent_id is None
                or (
                    c.author_handle == handle
                    and c.parent_id is not None
                    and next(
                        (
                            p
                            for p in self.platform.comments
                            if p.comment_id == c.parent_id
                        ),
                        c,
                    ).author_is_agent
                )
            )
            report.relations = sum(
                1 for key in self.platform.relationships if key[0] == persona.core.id
            )
            report.people = sum(
                1
                for o, r in self.story.relations.values()
                if o == persona.core.id and r.kind == "human"
            )
            for record in self.story.trace:
                if record.persona_id == persona.core.id:
                    steps = report.decisions
                    steps[record.step] = steps.get(record.step, 0) + 1

    async def day(self, day: int) -> None:
        posts = {hour: slot for slot, hour in enumerate(self.scenario.post_hours)}
        for hour in sorted({*posts, *self.scenario.engagement_hours}):
            await self.goto(self.at(day, hour))
            if (slot := posts.get(hour)) is not None:
                await self.each(lambda p, slot=slot: self.post(p, day, slot))  # type: ignore[misc]
            if hour in self.scenario.engagement_hours:
                await self.each(lambda p, hour=hour: self.engage(p, day, hour))  # type: ignore[misc]
        await self.goto(self.at(day, REFLECTION_HOUR))
        await self.each(lambda p: self.reflect(p, day))

    async def each(self, action: Callable[[Persona], Awaitable[None]]) -> None:
        """One persona after the other, so that a run is the same every time."""
        for persona in self.personas:
            await action(persona)

    # --- Posting ---

    async def post(self, persona: Persona, day: int, slot: int = 0) -> None:
        handle = persona.core.handle
        self.note(f"day {day}: @{handle} posts")
        before = set(self.platform.posts)
        run = await self.client.start_workflow(
            PostWorkflow.run,
            persona.core.id,
            # The slot is what the lab's entitlements read the post's format from.
            id=f"sim-post-{handle}-{day}-{slot}",
            task_queue=self.queue,
        )
        status = PostStatus()

        async def settled() -> bool:
            nonlocal status
            status = await run.query(PostWorkflow.status)
            return status.outcome in DONE

        await wait_until(
            settled, f"@{handle}'s post of day {day}", timeout=self.post_wait_s
        )
        self.note(f"day {day}: @{handle} post is {status.outcome} at {status.step}")
        if status.outcome == "awaiting_review":
            reason = self.scenario.rejections.get((handle, day))
            decision = ReviewDecision(
                decision="rejected" if reason else "approved", reason=reason
            )
            await run.signal(PostWorkflow.review, decision)
        try:
            final = await run.result()
        except WorkflowFailureError as exc:
            final = PostStatus(outcome="failed", reason=str(exc.cause or exc))
        report = self.reports[handle]
        post = next(
            (p for i, p in self.platform.posts.items() if i not in before), None
        )
        self.posted(persona, day, slot, post, final)
        report.posts.append(
            PostReport(
                day=day,
                outcome=final.outcome,
                topic=post.request.plan.topic if post else None,
                format=post.request.plan.format if post else None,
                retries=final.retries,
                reason=final.reason,
            )
        )

    def posted(
        self,
        persona: Persona,
        day: int,
        slot: int,
        post: SimPost | None,
        status: PostStatus,
    ) -> None:
        """For the lab: a post run ended. `post` is what it sent to review, if it did."""

    # --- Comments and replies ---

    async def engage(self, persona: Persona, day: int, hour: int) -> None:
        handle = persona.core.handle
        self.write_comments(persona, day, hour)
        run = await self.client.start_workflow(
            EngagementWorkflow.run,
            args=[persona.core.id, EngagementConfig(banter_odds_per_tick=1)],
            id=f"sim-engage-{handle}-{day}-{hour}",
            task_queue=self.queue,
        )
        result: EngagementResult = await run.result()
        self.engaged(persona, day, hour, result)
        self.note(
            f"day {day} {hour}:00 @{handle}: read {result.read}, budget "
            f"{result.budget}, replied {len(result.replied_to)}, "
            f"dropped {[d.reason for d in result.dropped]}, skipped {result.skipped}"
        )
        report = self.reports[handle]
        report.replies += len(result.replied_to)
        for dropped in result.dropped:
            counts = report.replies_dropped
            counts[dropped.reason] = counts.get(dropped.reason, 0) + 1

    def engaged(
        self, persona: Persona, day: int, hour: int, result: EngagementResult
    ) -> None:
        """For the lab: a reply tick ended."""

    def write_comments(self, persona: Persona, day: int, hour: int) -> None:
        handle = persona.core.handle
        report = self.reports[handle]
        for comment in self.scenario.due(handle, day, hour):
            if (handle, comment) in self.inserted:
                continue
            self.inserted.add((handle, comment))
            posts = self.platform.published(persona.core.id)
            if not posts:
                report.comments_skipped += 1
                continue
            written = self.at(comment.day, comment.hour)
            made = self.platform.add_comment(
                posts[-1], comment.author, comment.text, comment.likes, written
            )
            self.written[made.comment_id] = comment
            report.comments_received += 1

    # --- Reflection ---

    async def reflect(self, persona: Persona, day: int) -> None:
        run = await self.client.start_workflow(
            ReflectionWorkflow.run,
            persona.core.id,
            id=f"sim-reflect-{persona.core.handle}-{day}",
            task_queue=self.queue,
        )
        if await run.result() is not None:
            self.reports[persona.core.handle].reflections += 1


async def simulate(
    personas: list[Persona], scenario: Scenario, progress: bool = False
) -> SimReport:
    return await Simulation(personas, scenario, progress).run()

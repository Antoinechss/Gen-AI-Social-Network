"""A bench run: several genials in one simulated world, the crowd writing before every
reply round, the owner's nudges, and a record of what each day did.

It runs the real posting, reply and reflection workflows (tests/simulation/runner.py)
with fake media. Days can be run all at once (`run_days`) or one by one in play mode
(`opened` then `advance`)."""

import logging
import re
from collections import Counter
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel
from temporalio.client import WorkflowFailureError
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment

from genai_social.agents.reasoning import llm_output
from genai_social.agents.reasoning.context import NudgeHint
from genai_social.agents.reasoning.improvise import PICK_STEP as POST_PICK
from genai_social.agents.reasoning.ports import LLMClient, LLMTier, MediaImage
from genai_social.agents.reasoning.season import IDEAS_STEP, PICK_STEP
from genai_social.agents.schemas.loop import Comment
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.models import PostStatus
from genai_social.entitlements import Kind
from tests.fakes import FakeCosts
from tests.simulation.bench.crowd import CrowdPlan, Planned, commenter
from tests.simulation.bench.crowd_llm import ClientFor, PostView, write_line
from tests.simulation.lab_run import Day, _why
from tests.simulation.lab_world import LabEntitlements
from tests.simulation.runner import Simulation
from tests.simulation.scenario import Scenario
from tests.simulation.world import SimClock, SimPost

POST_HOURS = (9, 13)
FORMATS = ("photo", "video")
ENGAGEMENT_HOURS = (11, 15, 19)
POST_WAIT_S = 900.0


class DayEntitlements(LabEntitlements):
    """A photo and a video a day, as on the biggest plan. A big moment of the story gets the
    day's video, whichever slot it is in (ADR 0064); else the photo goes first."""

    def __init__(self, formats: Sequence[str]) -> None:
        super().__init__(formats)
        self.days: dict[tuple[UUID, date], list[str]] = {}
        self.last: dict[UUID, str] = {}

    def kind(
        self, persona_id: UUID, run_key: str, now: datetime, big: bool | None
    ) -> Literal["photo", "video"]:
        left = self.days.setdefault((persona_id, now.date()), list(self.formats))
        if not left:
            return "photo"
        wanted = left.pop(left.index("video") if big and "video" in left else 0)
        self.last[persona_id] = wanted
        return "video" if wanted == "video" else "photo"


def week_of(kinds: Mapping[Kind, int], offset: int = 0) -> list[list[str]]:
    """Seven days of posts for a weekly plan (entitlements.PLANS): as even as it can be,
    starting `offset` days in so that genials don't all post on the same days, with the
    videos last on the busiest days. Never more than POST_HOURS posts a day."""
    total = min(sum(kinds.values()), 7 * len(POST_HOURS))
    base, extra = divmod(total, 7)
    counts = [base] * 7
    for k in range(extra):
        counts[(offset + round(k * 7 / extra)) % 7] += 1
    days = [["photo"] * c for c in counts]
    busiest = sorted(range(7), key=lambda d: (-counts[d], (d - offset) % 7))
    videos = kinds.get("video", 0)
    while videos:
        placed = videos
        for d in busiest:
            if videos and "photo" in days[d]:
                days[d][len(days[d]) - 1 - days[d][::-1].index("photo")] = "video"
                videos -= 1
        if videos == placed:
            break
    return days


@dataclass
class BenchNudge:
    genial: str
    hint: NudgeHint
    at: datetime
    used_at: datetime | None = None
    offered: int = 0
    by_play: bool = False


@dataclass
class BenchNudges:
    """The Nudges port, per genial."""

    clock: SimClock
    by_id: dict[UUID, str]
    """Handle by persona id."""
    nudges: list[BenchNudge] = field(default_factory=list)

    def add(
        self, genial: str, text: str, at: datetime, *, play: bool = False
    ) -> BenchNudge:
        nudge = BenchNudge(
            genial, NudgeHint(id=uuid4(), text=text, at=at), at, by_play=play
        )
        self.nudges.append(nudge)
        return nudge

    async def unused(self, persona_id: UUID, limit: int) -> list[NudgeHint]:
        genial = self.by_id[persona_id]
        found = [
            n
            for n in self.nudges
            if n.genial == genial and n.used_at is None and n.at <= self.clock.now
        ]
        found.sort(key=lambda n: n.at)
        for nudge in found[:limit]:
            nudge.offered += 1
        return [n.hint for n in found[:limit]]

    async def take(self, persona_id: UUID, run_key: str, ids: Sequence[UUID]) -> None:
        pass

    async def filming(self, persona_id: UUID, run_key: str) -> None:
        pass

    async def release(self, run_key: str) -> None:
        pass

    async def mark_used(
        self, ids: Sequence[UUID], now: datetime, post_id: UUID | None = None
    ) -> None:
        for nudge in self.nudges:
            if nudge.hint.id in ids and nudge.used_at is None:
                nudge.used_at = now


REASON_CHARS = 160


class FirstTries(logging.Handler):
    """Counts the plans, drafts and specs refused at their first attempt, from what the
    output check logs (reasoning/llm_output.py)."""

    COUNTED = ("PostPlan", "PostDraft", "VisualSpec", "PhotoSpec", "Carousel")

    def __init__(self) -> None:
        super().__init__()
        self.counts: Counter[str] = Counter()
        self.reasons: Counter[str] = Counter()

    def emit(self, record: logging.LogRecord) -> None:
        args = record.args
        if isinstance(args, tuple) and len(args) > 2 and args[1] == 1:
            name = str(args[0])
            if name.startswith(self.COUNTED):
                self.counts[name] += 1
                # The rule only, with its numbers left out, so that equal ones add up.
                rule = re.sub(r"\d+", "N", str(args[4])) if len(args) > 4 else ""
                self.reasons[f"{name}: {rule[:REASON_CHARS]}"] += 1


class BenchCosts(FakeCosts):
    """Counts a genial's calls by step and day, as the ledger does: the daily limit on
    comments between genials reads it."""

    def __init__(self) -> None:
        super().__init__()
        self.by_day: Counter[tuple[UUID, str, date]] = Counter()

    async def calls_on_day(self, persona_id: UUID, step: str, at: datetime) -> int:
        return self.by_day[(persona_id, step, at.date())]


class CountedLLM:
    """The run's LLM, telling `costs` about each genial's calls."""

    def __init__(self, llm: LLMClient, costs: BenchCosts, clock: SimClock) -> None:
        self._llm, self._costs, self._clock = llm, costs, clock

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
        key = (persona.core.id, step, self._clock.now.date())
        self._costs.by_day[key] += 1
        return await self._llm.generate(
            persona=persona,
            step=step,
            tier=tier,
            system=system,
            prompt=prompt,
            output_type=output_type,
            validation_context=validation_context,
            images=images,
        )


@dataclass
class PostRun:
    genial: str
    day: int
    hour: int
    slot: int
    format: str
    outcome: str
    reason: str | None
    post: SimPost | None


@dataclass
class Written:
    """A comment a person wrote, and who they are in the crowd."""

    comment: Comment
    genial: str
    day: int
    type: str
    claim: bool = False


class BenchSimulation(Simulation):
    def __init__(
        self,
        personas: Sequence[Persona],
        *,
        llm: LLMClient,
        crowd_llm: ClientFor,
        plan: CrowdPlan,
        progress: bool = False,
        over_cap: Callable[[], bool] | None = None,
        weekly: Mapping[Kind, int] | None = None,
    ) -> None:
        clock = SimClock()
        self.weekly = weekly
        """Posts a week, by kind, as a plan gives them; None: a photo and a video a day."""
        self.today: dict[tuple[UUID, int], list[str]] = {}
        self.plan = plan
        self.crowd_llm = crowd_llm
        self.over_cap = over_cap or (lambda: False)
        self.by_handle = {p.core.handle: p for p in personas}
        self.nudges = BenchNudges(clock, {p.core.id: p.core.handle for p in personas})
        self.posts_log: list[PostRun] = []
        self.human: list[Written] = []
        self.refused = FirstTries()
        costs = BenchCosts()
        self.formats = DayEntitlements(FORMATS)
        self.failures: list[str] = []
        self.days_by: dict[str, list[Day]] = {p.core.handle: [] for p in personas}
        self.day_count = 0
        self._crowd_done: set[Planned] = set()
        self._nudges_placed = False
        self._seen: set[object] = set()
        super().__init__(
            list(personas),
            Scenario(
                days=1,
                engagement_hours=ENGAGEMENT_HOURS,
                post_hours=POST_HOURS,
            ),
            progress,
            llm=CountedLLM(llm, costs, clock),
            costs=costs,
            nudges=self.nudges,
            entitlements=self.formats.port,
            clock=clock,
            post_wait_s=POST_WAIT_S,
        )

    # --- Running ---

    @asynccontextmanager
    async def opened(self) -> AsyncIterator["BenchSimulation"]:
        """The world, open: `advance` runs days in it (play mode keeps it open)."""
        self.env = await WorkflowEnvironment.start_time_skipping(
            data_converter=pydantic_data_converter
        )
        checks = logging.getLogger(llm_output.__name__)
        checks.addHandler(self.refused)
        try:
            async with self._world():
                yield self
        finally:
            checks.removeHandler(self.refused)

    @asynccontextmanager
    async def _world(self) -> AsyncIterator[None]:
        async with self.env:
            self.client = self.env.client
            now = await self.env.get_current_time()
            tomorrow = (now + timedelta(days=1)).astimezone(UTC)
            self.origin = tomorrow.replace(hour=8, minute=0, second=0, microsecond=0)
            await self.introduce_everyone()
            # See Simulation.run: automatic skipping jumps years ahead.
            with self.env.auto_time_skipping_disabled():
                async with self.worker():
                    yield

    async def advance(self, days: int = 1) -> None:
        for _ in range(days):
            if self.over_cap():
                return
            await self.day(self.day_count)
            for handle in self.days_by:
                self.days_by[handle].append(self._new_today(self.by_handle[handle]))
            self.day_count += 1

    async def run_days(self, days: int) -> None:
        async with self.opened():
            await self.advance(days)

    async def day(self, day: int) -> None:
        if not self._nudges_placed:  # the clock's origin is only known once it runs
            self._nudges_placed = True
            for nudge in self.plan.nudges:
                self.nudges.add(
                    nudge.genial, nudge.text, self.at(nudge.day, nudge.hour)
                )
        if self.weekly is not None:
            for n, persona in enumerate(self.by_handle.values()):
                kinds = week_of(self.weekly, offset=n)[day % 7]
                pid = persona.core.id
                self.today[(pid, day)] = kinds
                when = self.at(day, POST_HOURS[0]).date()
                self.formats.days[(pid, when)] = list(kinds)
        await super().day(day)

    # --- Hooks ---

    def posted(
        self,
        persona: Persona,
        day: int,
        slot: int,
        post: SimPost | None,
        status: PostStatus,
    ) -> None:
        self.posts_log.append(
            PostRun(
                persona.core.handle,
                day,
                POST_HOURS[slot],
                slot,
                self.formats.last.get(persona.core.id, FORMATS[slot]),
                status.outcome,
                status.reason,
                post,
            )
        )

    async def post(self, persona: Persona, day: int, slot: int = 0) -> None:
        if self.over_cap():
            return
        planned = self.today.get((persona.core.id, day))
        if planned is not None and slot >= len(planned):
            return  # the genial's plan has no post here
        await super().post(persona, day, slot)

    async def engage(self, persona: Persona, day: int, hour: int) -> None:
        if self.over_cap():
            return
        await self.crowd_writes(persona, day, hour)
        try:
            await super().engage(persona, day, hour)
        except WorkflowFailureError as exc:
            self.failures.append(
                f"@{persona.core.handle} day {day + 1} {hour}:00 replies failed: {_why(exc)}"
            )

    async def reflect(self, persona: Persona, day: int) -> None:
        if self.over_cap():
            return
        try:
            await super().reflect(persona, day)
        except WorkflowFailureError as exc:
            self.failures.append(
                f"@{persona.core.handle} day {day + 1} reflection failed: {_why(exc)}"
            )

    # --- The crowd ---

    async def crowd_writes(self, persona: Persona, day: int, hour: int) -> None:
        genial = persona.core.handle
        for planned in self.plan.due(genial, day, hour):
            if planned in self._crowd_done or self.over_cap():
                continue
            self._crowd_done.add(planned)
            post = self.post_for(genial, planned.day, planned.slot)
            who = commenter(planned.author)
            if post is None or who is None:
                continue
            parent = (
                self.comment_by(post, planned.reply_to) if planned.reply_to else None
            )
            if planned.reply_to and parent is None:
                continue
            text = await write_line(
                self.crowd_llm,
                who,
                planned,
                self.view(post),
                self.remembered(planned.author, genial),
                parent.text if parent else None,
            )
            made = self.platform.add_comment(
                post,
                planned.author,
                text,
                planned.likes,
                self.at(planned.day, planned.hour),
                parent=parent,
            )
            self.human.append(
                Written(made, genial, planned.day, who.type, planned.claim is not None)
            )

    def write_by_hand(
        self, genial: str, author: str, text: str, *, answering: Comment | None = None
    ) -> Comment | None:
        """Play mode: a comment the owner writes as `author`, now, on the latest post."""
        persona = self.by_handle[genial]
        posts = self.platform.published(persona.core.id)
        if answering is not None:
            post = self.platform.posts[answering.post_id]
        elif posts:
            post = posts[-1]
        else:
            return None
        made = self.platform.add_comment(
            post,
            author,
            text,
            0,
            self.clock.now + timedelta(minutes=1),
            parent=answering,
        )
        self.human.append(Written(made, genial, max(0, self.day_count - 1), "play"))
        return made

    def post_for(self, genial: str, day: int, slot: int) -> SimPost | None:
        """The post the comment is about, or the latest one a person can see."""
        for run in self.posts_log:
            if (
                (run.genial, run.day, run.slot) == (genial, day, slot)
                and run.post
                and run.post.status == "published"
            ):
                return run.post
        posts = self.platform.published(self.by_handle[genial].core.id)
        return posts[-1] if posts else None

    def comment_by(self, post: SimPost, author: str | None) -> Comment | None:
        found = [
            c
            for c in self.platform.comments
            if c.post_id == post.post_id and c.author_handle == author
        ]
        return found[-1] if found else None

    def view(self, post: SimPost) -> PostView:
        persona = self.by_handle[self.platform.handles[post.persona_id]]
        return PostView(
            persona.core.handle,
            persona.core.display_name,
            post.request.caption,
            said(post),
            post.request.plan.format,
        )

    def remembered(self, author: str, genial: str, last: int = 4) -> list[str]:
        """What this person wrote to the genial before, and what it answered."""
        persona = self.by_handle[genial]
        mine = {
            p.post_id
            for p in self.platform.posts.values()
            if p.persona_id == persona.core.id
        }
        lines = []
        for comment in self.platform.comments:
            if comment.post_id not in mine or comment.author_handle != author:
                continue
            lines.append(f"you wrote: {comment.text}")
            for reply in self.platform.comments:
                if reply.parent_id == comment.comment_id and reply.author_is_agent:
                    lines.append(f"@{genial} answered: {reply.text}")
        return lines[-last:]

    # --- What a day added (as the lab's, for each genial) ---

    def _new(self, key: object) -> bool:
        if key in self._seen:
            return False
        self._seen.add(key)
        return True

    def _new_today(self, persona: Persona) -> Day:
        pid: UUID = persona.core.id
        story = self.story
        day = Day()
        day.events = sorted(
            (
                e
                for owner, e, _ in story.events.values()
                if owner == pid and self._new(e.event_id)
            ),
            key=lambda e: e.at,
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
            if owner == pid and self._new(("day", pid, when, d.text))
        ]
        day.reflections = [
            r
            for at, r in self.memories.reflections(pid)
            if self._new(("reflection", pid, at))
        ]
        day.checks = [
            record
            for n, record in enumerate(story.trace)
            if record.persona_id == pid
            and (
                record.output.get("result") == "failed"
                # Which season, or which of three posts, and why.
                or record.step in (IDEAS_STEP, PICK_STEP, POST_PICK)
            )
            and self._new(("check", n))
        ]
        versions = story.stories.get(pid, [])
        day.story = versions[-1].state if versions else None
        return day


def said(post: SimPost) -> str:
    spec = post.context.spec if post.context else None
    return (spec.narration_script or "") if spec else ""

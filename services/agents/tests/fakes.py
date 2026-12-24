"""In-memory fakes for the pipeline ports. No network, fully scripted."""

import asyncio
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel

from genai_social.agents.media_limits import VideoLimits, load_video_limits
from genai_social.agents.reasoning.banter import ThreadView
from genai_social.agents.reasoning.llm_output import validate_with_retries
from genai_social.agents.reasoning.ports import (
    RECENT_TOPICS_WINDOW,
    BudgetExceeded,
    CostOutcome,
    LLMTier,
    MediaImage,
    MediaSyncResult,
    PipelineDeps,
    ReviewContext,
    TopicMatch,
    WorkflowRef,
)
from genai_social.agents.schemas.engagement import DailyReflection, ReplyRecord
from genai_social.agents.schemas.loop import (
    Comment,
    GenerationSpec,
    Observation,
    PublishRequest,
)
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.tools.fetch import FetchedPage, FetchFailed, check_url
from genai_social.llm.budget import (
    HOLD_STEP,
    MEDIA,
    BudgetLimits,
    CostReservation,
    Settlement,
    Spent,
    check_limits,
    day_start,
    hold_credit,
    hold_id,
    week_start,
)
from genai_social.llm.tracing import CallInfo, Usage


@dataclass(frozen=True)
class LLMCall:
    output_type: type[BaseModel]
    prompt: str
    profile: str
    tier: LLMTier
    step: str
    images: tuple[MediaImage, ...] = ()


class FakeLLM:
    """Returns scripted responses per output type, in order; the last one repeats."""

    def __init__(self, responses: Iterable[BaseModel]) -> None:
        self.responses: dict[type[BaseModel], list[BaseModel]] = {}
        for response in responses:
            self.responses.setdefault(type(response), []).append(response)
        self.calls: list[LLMCall] = []
        self.errors: dict[type[BaseModel], Exception] = {}
        """Raised instead of answering, per output type."""

    def script(self, *responses: BaseModel) -> None:
        """Replace the queue for each given response's type."""
        for output_type in {type(r) for r in responses}:
            self.responses[output_type] = [
                r for r in responses if type(r) is output_type
            ]

    def count(self, output_type: type[BaseModel]) -> int:
        return len(self.prompts(output_type))

    def prompts(self, output_type: type[BaseModel]) -> list[str]:
        return [c.prompt for c in self.calls if c.output_type is output_type]

    def tiers(self, output_type: type[BaseModel]) -> set[LLMTier]:
        return {c.tier for c in self.calls if c.output_type is output_type}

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
        """Each scripted response is one model attempt, validated (with context) the
        way a real client must: invalid answers are fed back and retried."""
        if output_type in self.errors:
            self.calls.append(
                LLMCall(output_type, prompt, persona.core.llm_profile, tier, step)
            )
            raise self.errors[output_type]

        async def complete(attempt_prompt: str) -> dict[str, Any]:
            self.calls.append(
                LLMCall(
                    output_type,
                    attempt_prompt,
                    persona.core.llm_profile,
                    tier,
                    step,
                    tuple(images),
                )
            )
            queue = self.responses.get(output_type)
            if not queue:
                raise AssertionError(f"no scripted response for {output_type.__name__}")
            response = queue.pop(0) if len(queue) > 1 else queue[0]
            return response.model_dump()

        return await validate_with_retries(
            complete, prompt, output_type, validation_context
        )


class FakeMedia:
    """Optionally blocked until `gate` is set, or failing (`errors`, raised in order)."""

    def __init__(
        self, gate: asyncio.Event | None = None, errors: Iterable[Exception] = ()
    ) -> None:
        self.specs: list[GenerationSpec] = []
        self.parts: list[int] = []
        self.paid_by: list[tuple[UUID, str]] = []
        self.gate = gate
        self.errors = list(errors)
        self.previews: tuple[MediaImage, ...] = ()
        self.quiet: dict[str, tuple[tuple[float, float], ...]] = {}
        self.spliced: list[tuple[str, str, float, float]] = []
        self.affordable = True
        self.reference_images: tuple[MediaImage, ...] = (
            MediaImage("image/png", b"reference"),
        )

    async def video_affordable(self, persona: Persona, seconds: float) -> bool:
        return self.affordable

    async def generate(
        self, spec: GenerationSpec, *, persona: Persona, step: str, part: int = 0
    ) -> str:
        self.specs.append(spec)
        self.parts.append(part)
        self.paid_by.append((persona.core.id, step))
        if self.gate is not None:
            await self.gate.wait()
        if self.errors:
            raise self.errors.pop(0)
        extension = "mp4" if spec.media_type == "video" else "png"
        return f"fake://media/{len(self.specs)}.{extension}"

    async def can_narrate(self, persona: Persona) -> bool:
        return persona.module.voice is not None

    async def preview(self, media_uri: str) -> tuple[MediaImage, ...]:
        return self.previews

    async def references(self, persona: Persona) -> tuple[MediaImage, ...]:
        return self.reference_images if persona.module.kind == "embodied" else ()

    async def silences(
        self, media_uri: str, *, noise_db: float, min_s: float
    ) -> tuple[tuple[float, float], ...] | None:
        """`quiet[media_uri]`, or None (can't be heard)."""
        return self.quiet.get(media_uri)

    async def splice(
        self, media_uri: str, part_uri: str, start_s: float, end_s: float
    ) -> str:
        self.spliced.append((media_uri, part_uri, start_s, end_s))
        return f"fake://media/spliced-{len(self.spliced)}.mp4"


PAGE_TEXT = (
    "Cooked lentils provide about 9 grams of protein per 100 grams. "
    "Lentils are also a good source of fibre."
)


class FakePages:
    """Every allowed URL has the same page, except those in `failures`."""

    def __init__(self) -> None:
        self.text = PAGE_TEXT
        self.failures: dict[str, str] = {}
        self.fail_all: str | None = None
        self.requested: list[str] = []

    async def fetch(self, url: str, domains: tuple[str, ...]) -> FetchedPage:
        self.requested.append(url)
        check_url(url, domains)
        if reason := self.fail_all or self.failures.get(url):
            raise FetchFailed(reason)
        return FetchedPage(url, "A page", self.text)


class FakeMemory:
    def __init__(
        self,
        topics: Iterable[str] = (),
        events: Iterable[str] = (),
        replies: Iterable[ReplyRecord] = (),
    ) -> None:
        self.topics = list(topics)
        self.events = list(events)
        self.event_times: dict[int, datetime] = {}
        self.event_keys: set[UUID] = set()
        self.posts: list[PublishRequest] = []
        self.feedback_log: list[tuple[datetime, str]] = []
        self.replies = list(replies)
        self.cursor: datetime | None = None
        self.reflections: list[tuple[datetime, DailyReflection]] = []

    @property
    def feedback(self) -> list[str]:
        return [text for _, text in self.feedback_log]

    async def recent_topics(self, persona_id: UUID, limit: int) -> tuple[str, ...]:
        return tuple(self.topics[-limit:])

    async def similar_topics(
        self,
        persona_id: UUID,
        topic: str,
        threshold: float,
        *,
        recent: int = RECENT_TOPICS_WINDOW,
    ) -> tuple[TopicMatch, ...]:
        """Fake similarity: 1.0 for a case/whitespace-insensitive exact match, else 0."""
        wanted = " ".join(topic.casefold().split())
        return tuple(
            TopicMatch(t, 1.0)
            for t in self.topics[-recent:]
            if " ".join(t.casefold().split()) == wanted and threshold <= 1.0
        )

    def now(self) -> datetime:
        return datetime.now(UTC)

    async def life_events(
        self, persona_id: UUID, since: datetime | None = None
    ) -> tuple[str, ...]:
        # An event a test put there without a time counts as recent.
        return tuple(
            e
            for i, e in enumerate(self.events)
            if since is None or self.event_times.get(i, since) >= since
        )

    async def log_life_event(
        self, persona_id: UUID, event: str, request_id: UUID | None = None
    ) -> None:
        """Idempotent per request_id, like PostgresMemoryStore."""
        if request_id is not None:
            if request_id in self.event_keys:
                return
            self.event_keys.add(request_id)
        self.event_times[len(self.events)] = self.now()
        self.events.append(event)

    async def record_post(self, request: PublishRequest) -> None:
        """Idempotent per request_id, like PostgresMemoryStore."""
        if request.request_id is not None and any(
            p.request_id == request.request_id for p in self.posts
        ):
            return
        self.posts.append(request)
        self.topics.append(request.plan.topic)

    async def record_review_feedback(self, persona_id: UUID, feedback: str) -> None:
        self.feedback_log.append((datetime.now(UTC), feedback))

    async def review_feedback(self, persona_id: UUID, limit: int) -> tuple[str, ...]:
        return tuple(self.feedback[-limit:])

    async def review_feedback_since(
        self, persona_id: UUID, since: datetime
    ) -> tuple[str, ...]:
        return tuple(text for at, text in self.feedback_log if at >= since)

    async def engagement_cursor(self, persona_id: UUID) -> datetime | None:
        return self.cursor

    async def set_engagement_cursor(self, persona_id: UUID, cursor: datetime) -> None:
        self.cursor = cursor

    async def replied_comment_ids(
        self, persona_id: UUID, comment_ids: tuple[UUID, ...]
    ) -> frozenset[UUID]:
        replied = {r.comment_id for r in self.replies}
        return frozenset(c for c in comment_ids if c in replied)

    async def record_reply(self, persona_id: UUID, reply: ReplyRecord) -> None:
        self.replies.append(reply)

    async def replies_since(
        self, persona_id: UUID, since: datetime
    ) -> tuple[ReplyRecord, ...]:
        return tuple(r for r in self.replies if r.replied_at >= since)

    async def store_daily_reflection(
        self, persona_id: UUID, reflection: DailyReflection, at: datetime
    ) -> None:
        self.reflections.append((at, reflection))

    async def reflection_comment_ids(self, persona_id: UUID) -> tuple[UUID, ...]:
        return tuple(i for _, r in self.reflections for i in r.comment_ids)

    async def erase_reflections(
        self, persona_id: UUID, comment_ids: Sequence[UUID]
    ) -> int:
        gone = set(comment_ids)
        kept = [(at, r) for at, r in self.reflections if not gone & set(r.comment_ids)]
        erased = len(self.reflections) - len(kept)
        self.reflections = kept
        return erased

    async def latest_daily_reflection(self, persona_id: UUID) -> DailyReflection | None:
        return (
            max(self.reflections, key=lambda r: r[0])[1] if self.reflections else None
        )


@dataclass(frozen=True)
class PublishedAgentComment:
    comment_id: UUID
    persona_id: UUID
    post_id: UUID
    parent_id: UUID | None
    text: str
    idempotency_key: str


@dataclass(frozen=True)
class PublishedReply:
    reply_id: UUID
    comment_id: UUID
    text: str
    idempotency_key: str


class FakePlatform:
    def __init__(
        self, observation: Observation, comments: Iterable[Comment] = ()
    ) -> None:
        self.observation = observation
        self.comments = list(comments)
        self.submitted: list[PublishRequest] = []
        self.contexts: list[ReviewContext | None] = []
        self.submitted_event = asyncio.Event()
        """Set once a post is submitted for review (wait on it instead of sleeping)."""
        self.published_replies: list[PublishedReply] = []
        self.comment_queries: list[datetime | None] = []
        self.threads: list[ThreadView] = []
        self.comments_on_others_today = 0
        self.agents: dict[str, UUID] = {}
        self.agent_comments: list[PublishedAgentComment] = []
        self.relationships: dict[
            tuple[UUID, UUID], tuple[str, float, bool, tuple[str, ...]]
        ] = {}
        self.erased: set[UUID] = set()
        """Ids of comments that a person deleted."""
        self.published_posts: list[UUID] = []
        self.rejected_posts: list[tuple[UUID, str]] = []
        self.captures: list[datetime] = []
        """`at` of every capture_metrics attempt, failed ones included."""
        self.capture_failures = 0
        """How many capture_metrics attempts to fail first."""
        self.prunes: list[datetime] = []
        """`at` of every prune_metrics attempt, failed ones included."""
        self.prune_failures = 0

    async def observe(self, persona_id: UUID) -> Observation:
        return self.observation

    async def capture_metrics(self, at: datetime) -> int:
        self.captures.append(at)
        if len(self.captures) <= self.capture_failures:
            raise ConnectionError("database unavailable")
        return len(self.observation.recent_posts)

    async def prune_metrics(self, at: datetime) -> int:
        self.prunes.append(at)
        if len(self.prunes) <= self.prune_failures:
            raise ConnectionError("database unavailable")
        return 7

    async def submit_for_review(
        self, request: PublishRequest, context: ReviewContext | None = None
    ) -> None:
        self.submitted.append(request)
        self.contexts.append(context)
        self.submitted_event.set()

    async def publish_post(self, request_id: UUID) -> None:
        self.published_posts.append(request_id)

    async def mark_rejected(self, request_id: UUID, reason: str) -> None:
        self.rejected_posts.append((request_id, reason))

    async def comments_since(
        self, persona_id: UUID, since: datetime | None
    ) -> tuple[Comment, ...]:
        self.comment_queries.append(since)
        return tuple(c for c in self.comments if since is None or c.created_at > since)

    async def recent_threads(self, since: datetime) -> tuple[ThreadView, ...]:
        return tuple(self.threads)

    async def comments_on_others_since(self, persona_id: UUID, since: datetime) -> int:
        return self.comments_on_others_today

    async def agent_ids(self, handles: Sequence[str]) -> dict[str, UUID]:
        return {h: self.agents[h] for h in handles if h in self.agents}

    async def publish_comment(
        self,
        persona_id: UUID,
        post_id: UUID,
        parent_id: UUID | None,
        text: str,
        idempotency_key: str,
        floor: int = 2,
    ) -> UUID:
        known = {c.idempotency_key: c.comment_id for c in self.agent_comments}
        if idempotency_key in known:
            return known[idempotency_key]
        made = PublishedAgentComment(
            uuid4(), persona_id, post_id, parent_id, text, idempotency_key
        )
        self.agent_comments.append(made)
        return made.comment_id

    async def save_agent_relationship(
        self,
        persona_id: UUID,
        other_id: UUID,
        type_: str,
        strength: float,
        follows: bool,
        moments: Sequence[str],
    ) -> None:
        self.relationships[persona_id, other_id] = (
            type_,
            strength,
            follows,
            tuple(moments),
        )

    async def purge_removed_comments(self, at: datetime) -> int:
        return 0

    async def erased_ids(self, ids: Sequence[UUID]) -> frozenset[UUID]:
        return frozenset(i for i in ids if i in self.erased)

    async def publish_reply(
        self, persona_id: UUID, comment_id: UUID, text: str, idempotency_key: str
    ) -> UUID:
        reply = PublishedReply(uuid4(), comment_id, text, idempotency_key)
        self.published_replies.append(reply)
        return reply.reply_id


class FakePersonas:
    def __init__(self, *personas: Persona) -> None:
        self.personas = {persona.core.id: persona for persona in personas}

    async def get(self, persona_id: UUID) -> Persona:
        return self.personas[persona_id]

    async def all(self) -> tuple[Persona, ...]:
        return tuple(self.personas.values())


class FakeDeps:
    """Holds the concrete fakes so tests can inspect them, plus the PipelineDeps view."""

    def __init__(
        self,
        llm: FakeLLM,
        observation: Observation,
        memory: FakeMemory,
        persona: Persona,
        media: FakeMedia | None = None,
        likes_choose_topics: bool = False,
        story_mode: Literal["improvised", "seasons"] = "seasons",
    ) -> None:
        self.llm = llm
        self.media = media or FakeMedia()
        self.memory = memory
        self.platform = FakePlatform(observation)
        self.personas = FakePersonas(persona)
        self.costs = FakeCosts()
        self.pages = FakePages()
        self.video_limits: VideoLimits = load_video_limits()
        self.public_media = FakePublicMedia(self.platform)
        self.deps = PipelineDeps(
            llm=self.llm,
            media=self.media,
            memory=self.memory,
            platform=self.platform,
            personas=self.personas,
            costs=self.costs,
            pages=self.pages,
            video_limits=self.video_limits,
            public_media=self.public_media,
            likes_choose_topics=likes_choose_topics,
            story_mode=story_mode,
        )


class FakePublicMedia:
    """Records what was made public, and in which state its post was."""

    def __init__(self, platform: "FakePlatform") -> None:
        self._platform = platform
        self.published: list[tuple[str, tuple[UUID, ...]]] = []
        self.error: Exception | None = None
        self.syncs = 0

    async def publish(self, media_uri: str) -> None:
        if self.error:
            raise self.error
        self.published.append((media_uri, tuple(self._platform.published_posts)))

    async def withdraw(self, media_uri: str) -> None:
        raise AssertionError("no workflow withdraws media")

    async def sync(self) -> MediaSyncResult:
        self.syncs += 1
        return MediaSyncResult(published=1)


class FakeLedger:
    """The cost ledger, in memory. Amounts are in USD."""

    def __init__(self) -> None:
        self.reservations: dict[UUID, CostReservation] = {}
        self.settlements: dict[UUID, Settlement] = {}
        self.settle_error: Exception | None = None

    def cost(self, call_id: UUID) -> Decimal:
        settled = self.settlements.get(call_id)
        return (
            settled.cost_usd if settled else self.reservations[call_id].worst_case_usd
        )

    @property
    def total(self) -> Decimal:
        return sum(map(self.cost, self.reservations), Decimal(0))

    async def spent(
        self, persona_id: UUID | None, at: datetime, spawn_id: UUID | None = None
    ) -> Spent:
        def total(keep: Callable[[CostReservation], bool]) -> Decimal:
            kept = (i for i, r in self.reservations.items() if keep(r))
            return sum(map(self.cost, kept), Decimal(0))

        def agents(r: CostReservation) -> bool:
            return r.spawn_id is None

        return Spent(
            global_today=total(
                lambda r: agents(r) and day_start(r.ts) == day_start(at)
            ),
            persona_today=total(
                lambda r: (
                    agents(r)
                    and day_start(r.ts) == day_start(at)
                    and r.persona_id == persona_id
                )
            ),
            media_this_week=total(
                lambda r: (
                    agents(r)
                    and week_start(r.ts) == week_start(at)
                    and r.category in MEDIA
                )
            ),
            spawn_today=total(
                lambda r: r.spawn_id is not None and day_start(r.ts) == day_start(at)
            ),
            spawn_total=total(
                lambda r: spawn_id is not None and r.spawn_id == spawn_id
            ),
        )

    async def reserve(self, reservation: CostReservation) -> None:
        if reservation.call_id in self.reservations:
            return
        spent = await self.spent(
            reservation.persona_id, reservation.ts, reservation.spawn_id
        )
        held = self._held(reservation)
        if held is not None:  # the call uses up room that was kept for it
            held_id, credit, same_day = held
            spent = replace(
                spent,
                spawn_total=spent.spawn_total - credit,
                spawn_today=spent.spawn_today - (credit if same_day else 0),
            )
        check_limits(reservation, spent)
        if held is not None:
            old = self.reservations[held_id]
            self.reservations[held_id] = replace(
                old, worst_case_usd=old.worst_case_usd - held[1]
            )
        self.reservations[reservation.call_id] = reservation

    def _held(self, r: CostReservation) -> tuple[UUID, Decimal, bool] | None:
        if r.spawn_id is None or r.step == HOLD_STEP:
            return None
        found = self.reservations.get(hold_id(r.spawn_id))
        if found is None or found.worst_case_usd <= 0:
            return None
        credit = hold_credit(found.worst_case_usd, r.worst_case_usd)
        return found.call_id, credit, day_start(found.ts) == day_start(r.ts)

    async def hold(
        self,
        spawn_id: UUID,
        amount_usd: Decimal,
        ts: datetime,
        limits: BudgetLimits,
        *,
        topup: bool = False,
    ) -> bool:
        if topup:
            old = self.reservations.get(hold_id(spawn_id))
            if old is None:
                return False
            self.reservations[old.call_id] = replace(
                old, worst_case_usd=old.worst_case_usd + amount_usd
            )
            return True
        reservation = CostReservation(
            call_id=hold_id(spawn_id),
            ts=ts,
            category="video",
            provider="internal",
            model="hold",
            tier=None,
            persona_id=None,
            workflow_id=None,
            run_id=None,
            step=HOLD_STEP,
            worst_case_usd=amount_usd,
            langfuse_trace_id=None,
            limits=limits,
            spawn_id=spawn_id,
        )
        try:
            await self.reserve(reservation)
        except BudgetExceeded:
            return False
        return True

    async def release_hold(self, spawn_id: UUID) -> None:
        found = self.reservations.get(hold_id(spawn_id))
        if found is not None:
            self.reservations[found.call_id] = replace(found, worst_case_usd=Decimal(0))

    async def settle(self, call_id: UUID, settlement: Settlement) -> None:
        if self.settle_error:
            raise self.settle_error
        self.settlements.setdefault(call_id, settlement)


class FakeCosts:
    """CostTagger that records what it's asked."""

    def __init__(self) -> None:
        self.tagged: list[tuple[WorkflowRef, CostOutcome]] = []
        self.error: Exception | None = None
        self.calls_today: dict[str, int] = {}
        """Paid calls already in the ledger today, by step."""

    async def calls_on_day(self, persona_id: UUID, step: str, at: datetime) -> int:
        return self.calls_today.get(step, 0)

    async def tag_outcome(self, run: WorkflowRef, outcome: CostOutcome) -> int:
        if self.error:
            raise self.error
        self.tagged.append((run, outcome))
        return 1


class FakeTracer:
    def __init__(self) -> None:
        self.calls: list[tuple[CallInfo, Usage | str]] = []
        self.outputs: list[object | None] = []

    def trace_id(self, call_id: UUID) -> str | None:
        return call_id.hex

    def start(self, info: CallInfo) -> "FakeTrace":
        return FakeTrace(self, info)

    def shutdown(self) -> None: ...


@dataclass(frozen=True)
class FakeTrace:
    tracer: FakeTracer
    info: CallInfo

    def succeed(self, usage: Usage, output: object | None = None) -> None:
        self.tracer.outputs.append(output)
        self.tracer.calls.append((self.info, usage))

    def fail(self, reason: str) -> None:
        self.tracer.calls.append((self.info, reason))

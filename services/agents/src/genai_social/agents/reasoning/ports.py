"""Interfaces to external services. Tests and offline runs use fakes (genai_social.fakes)."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel

from genai_social.agents.media_limits import VideoLimits
from genai_social.agents.reasoning.banter import ThreadView
from genai_social.agents.reasoning.context import NudgeHint, NudgeMode
from genai_social.agents.schemas.drafting import PostCritique, SourcedNotes
from genai_social.agents.schemas.engagement import DailyReflection, ReplyRecord
from genai_social.agents.schemas.loop import (
    Comment,
    CritiqueResult,
    GenerationSpec,
    Observation,
    PublishRequest,
)
from genai_social.agents.schemas.memory import (
    AudienceSignal,
    CanonFact,
    ChapterSummary,
    DaySummary,
    DecisionRecord,
    MemoryChange,
    MemoryEvent,
    NewCanonFact,
    NewEvent,
    NewRelationship,
    NewSignal,
    RecallItem,
    Relationship,
    StoryState,
    StoryVersion,
)
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.tools.fetch import PageFetcher
from genai_social.entitlements import Standing
from genai_social.music.service import MusicService
from genai_social.places.place import Place


class TransientError(Exception):
    """Raised by clients for failures worth retrying: timeouts, rate limits, 5xx."""


class BudgetExceeded(Exception):
    """A paid call would pass a budget (daily, or weekly for media), so it wasn't
    sent. Not worth retrying: the step that needed it is skipped."""


EMBEDDING_DIMENSIONS = 384
"""Size of every embedding vector (Embedder output and pgvector columns)."""

DEFAULT_TOPIC_SIMILARITY_THRESHOLD = 0.82
RECENT_TOPICS_WINDOW = 20

Vector = list[float]

LLMTier = Literal["frontier", "mid", "cheap"]
"""Only fact checks, final specs and media critiques use frontier. The rest of posting,
and the daily reflection, use mid; engagement uses cheap."""


@dataclass(frozen=True)
class MediaImage:
    """An image a model can look at."""

    media_type: Literal["image/jpeg", "image/png", "image/webp"]
    data: bytes = field(repr=False)
    max_side: int | None = None
    """No side is longer than this, in pixels, if known. It limits what it can cost."""


class PersonaRepository(Protocol):
    async def get(self, persona_id: UUID) -> Persona: ...

    async def all(self) -> tuple[Persona, ...]: ...


class LLMClient(Protocol):
    """Structured LLM calls: every call returns a validated Pydantic model.

    The model is resolved from (the persona's llm_profile, tier) via
    config/llm_models.toml (see genai_social.agents.llm_models), never hard-coded.
    `persona` and `step` say who pays for the call and label its trace; a paid
    client raises BudgetExceeded instead of passing a budget. Implementations must
    validate through `llm_output.validate_with_retries`, passing
    `validation_context` to Pydantic: validation errors go back to the model for
    up to MAX_OUTPUT_RETRIES retries, then OutputValidationError is raised.
    """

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
    ) -> T: ...


class Embedder(Protocol):
    """Text embeddings of size EMBEDDING_DIMENSIONS, one per input text. The local
    embedder is free; one that is paid for by the persona raises BudgetExceeded
    instead of passing a budget."""

    async def embed(
        self, texts: Sequence[str], *, persona_id: UUID
    ) -> list[Vector]: ...


@dataclass(frozen=True)
class TopicMatch:
    topic: str
    similarity: float
    """Cosine similarity in [-1, 1]; 1 means the same direction."""


class MediaClient(Protocol):
    """Image and video generation backend."""

    async def generate(
        self, spec: GenerationSpec, *, persona: Persona, step: str, part: int = 0
    ) -> str:
        """`part` tells apart the images of one photo post made by one activity.
        Generate media for the spec, save it in our own storage and return its URI
        there, never the provider's. `persona` pays for it, and its own voice and
        reference files are used. A paid client raises BudgetExceeded instead of
        passing a budget, and never pays twice when an activity is retried."""
        ...

    async def video_affordable(self, persona: Persona, seconds: float) -> bool:
        """Whether a video of this length, with sound, would fit every budget now."""
        ...

    async def can_narrate(self, persona: Persona) -> bool:
        """Whether a video can be narrated in this persona's own voice. If not, it has
        no narration: never another voice. With a paid provider, creating the voice
        also needs the owner's approval."""
        ...

    async def preview(self, media_uri: str) -> tuple[MediaImage, ...]:
        """The image itself, or frames of the video, for a model to look at. Empty if
        there is nothing to see (placeholders)."""
        ...

    async def references(self, persona: Persona) -> tuple[MediaImage, ...]:
        """An embodied persona's reference images, for a model to compare the media
        with. Empty for other personas, and if there are none (placeholders)."""
        ...

    async def silences(
        self, media_uri: str, *, noise_db: float, min_s: float
    ) -> tuple[tuple[float, float], ...] | None:
        """A video's quiet stretches (start, end in seconds), under `noise_db` and at
        least `min_s` long. None if it can't be heard (an image, a placeholder)."""
        ...

    async def splice(
        self, media_uri: str, part_uri: str, start_s: float, end_s: float
    ) -> str:
        """A new video: this one with its seconds from `start_s` to `end_s` replaced by
        the start of `part_uri` (a shot made again, ADR 0079), saved as our own. The
        same splice asked again gives the same URI. Raises StepFailed."""
        ...


class MemoryStore(Protocol):
    """Persona memory: what it has posted and what has happened to it."""

    async def recent_topics(self, persona_id: UUID, limit: int) -> tuple[str, ...]: ...

    async def similar_topics(
        self,
        persona_id: UUID,
        topic: str,
        threshold: float,
        *,
        recent: int = RECENT_TOPICS_WINDOW,
    ) -> tuple[TopicMatch, ...]:
        """Topics among the persona's `recent` approved posts whose similarity to
        `topic` is >= threshold, most similar first."""
        ...

    async def life_events(
        self, persona_id: UUID, since: datetime | None = None
    ) -> tuple[str, ...]:
        """Oldest first; with `since`, only the ones logged after it."""
        ...

    async def log_life_event(
        self, persona_id: UUID, event: str, request_id: UUID | None = None
    ) -> None:
        """Append a life event. Idempotent per request_id: a second event for the
        same request is ignored; events without one are always added."""
        ...

    async def record_post(self, request: PublishRequest) -> None:
        """Store a reviewed post; an approved one's topic then counts as recently
        covered. Idempotent per request_id."""
        ...

    async def record_review_feedback(self, persona_id: UUID, feedback: str) -> None: ...

    async def review_feedback(self, persona_id: UUID, limit: int) -> tuple[str, ...]:
        """Most recent review feedback, oldest first."""
        ...

    async def review_feedback_since(
        self, persona_id: UUID, since: datetime
    ) -> tuple[str, ...]: ...

    # --- Engagement ---

    async def engagement_cursor(self, persona_id: UUID) -> datetime | None:
        """created_at of the newest comment already processed, if any."""
        ...

    async def set_engagement_cursor(
        self, persona_id: UUID, cursor: datetime
    ) -> None: ...

    async def replied_comment_ids(
        self, persona_id: UUID, comment_ids: tuple[UUID, ...]
    ) -> frozenset[UUID]:
        """The subset of comment_ids the persona has already replied to."""
        ...

    async def record_reply(self, persona_id: UUID, reply: ReplyRecord) -> None: ...

    async def replies_since(
        self, persona_id: UUID, since: datetime
    ) -> tuple[ReplyRecord, ...]: ...

    # --- Daily reflection ---

    async def store_daily_reflection(
        self, persona_id: UUID, reflection: DailyReflection, at: datetime
    ) -> None: ...

    async def latest_daily_reflection(
        self, persona_id: UUID
    ) -> DailyReflection | None: ...

    async def reflection_comment_ids(self, persona_id: UUID) -> tuple[UUID, ...]:
        """The human comments the stored reflections were made from."""
        ...

    async def erase_reflections(
        self, persona_id: UUID, comment_ids: Sequence[UUID]
    ) -> int:
        """A person deleted these comments: delete the stored reflections made from
        them (their lessons are made again from new days). Returns how many."""
        ...


@dataclass(frozen=True)
class WorkflowRef:
    """The PostWorkflow run waiting for a post's review signal. The run id matters:
    two runs can share a workflow id (schedule triggers in the same second)."""

    workflow_id: str
    run_id: str


@dataclass(frozen=True)
class ReviewContext:
    """What the admin reviewer needs beyond the post itself."""

    workflow: WorkflowRef | None = None
    critique: CritiqueResult | PostCritique | None = None
    """CritiqueResult for posts that were critiqued after their media."""
    spec: GenerationSpec | None = None
    """What the media was generated from, narration included."""
    sources: SourcedNotes | None = None
    """The verified quotes the post was written from; only knowledge posts have any."""
    intro: bool = False
    """A spawned genial's intro video."""


CostOutcome = Literal["published", "rejected", "dropped", "failed"]
"""What became of the post that a run's paid calls were for."""


class CostTagger(Protocol):
    async def tag_outcome(self, run: WorkflowRef, outcome: CostOutcome) -> int:
        """Tag every paid call of a run with its outcome; returns how many there are.
        Idempotent."""
        ...

    async def calls_on_day(self, persona_id: UUID, step: str, at: datetime) -> int:
        """How many paid calls of this step the persona has in the ledger on the UTC day
        of `at` (reservations, failed and retried calls included)."""
        ...


class VideoDays(Protocol):
    """Which days a persona's post is a video (ADR 0028). Shared by every persona: at
    most two videos a day in all, and two days a week each."""

    async def this_week(self, persona_id: UUID, today: date) -> tuple[date, ...]:
        """The persona's video days since Monday, today included."""
        ...

    async def claim(self, persona_id: UUID, today: date) -> bool:
        """Take today for a video, atomically. True if the persona has it, now or
        already; False if the day or the persona's week is full."""
        ...


class Nudges(Protocol):
    """The nudges owners paid for (`platform.genial_nudges`): short moderated texts that a
    genial's next post follows (ADR 0050), or in `soft` mode may take into account."""

    async def unused(self, persona_id: UUID, limit: int) -> list[NudgeHint]:
        """The genial's nudges that no post has used yet, oldest first."""
        ...

    async def take(self, persona_id: UUID, run_key: str, ids: Sequence[UUID]) -> None:
        """This post run is written around these; any other it held waits again."""
        ...

    async def filming(self, persona_id: UUID, run_key: str) -> None:
        """The media of the run's post is being made."""
        ...

    async def release(self, run_key: str) -> None:
        """The run ended: what it held and did not post waits again."""
        ...

    async def mark_used(
        self, ids: Sequence[UUID], now: datetime, post_id: UUID | None = None
    ) -> None:
        """Mark them used by the post. A nudge already used keeps its first time."""
        ...


class Entitlements(Protocol):
    """What a spawned genial may post (ADR 0043). A house genial is not spawned: its posts
    are planned by its cadence, the shared video calendar and the agents' budgets."""

    async def is_spawned(self, persona_id: UUID) -> bool: ...

    async def claim(
        self, persona_id: UUID, run_key: str, now: datetime, big: bool | None = None
    ) -> Literal["photo", "video"] | None:
        """Take one post from the genial's entitlements for this run (the same run asking
        again gets the same claim); None if it has none left. `big`: whether the post is
        one of the story's big moments, which get the videos; None if there is no story."""
        ...

    async def holds(self, run_key: str) -> bool:
        """Whether the run still has its claim."""
        ...

    async def release(self, run_key: str, now: datetime) -> bool:
        """The run didn't end published: give the post back. Safe to repeat."""
        ...

    async def live(self) -> list[UUID]:
        """The spawned genials that are public, active and not paused: the ones that may be
        due for a post."""
        ...

    async def standing(self, persona_id: UUID, now: datetime) -> "Standing":
        """Where a genial stands: what it may still post, and when it last tried."""
        ...

    async def grant_ticket(
        self, persona_id: UUID, spawn_id: UUID, now: datetime
    ) -> bool:
        """Write the ticket's lines (an intro and a photo a week for four weeks, from now).
        Once per spawn: False if they were written already."""
        ...


@dataclass(frozen=True)
class PublishedPost:
    post_id: UUID
    caption: str


class AgentPlaces(Protocol):
    """The map's pins and status lines (docs/plans/world-map.md)."""

    async def get(self, persona_id: UUID) -> Place | None: ...

    async def save(
        self,
        persona_id: UUID,
        place: Place,
        status: str | None,
        story_version: int | None,
    ) -> None:
        """Move the pin, and replace the status waiting for approval (None: none).
        The approved one stays."""
        ...

    async def save_home(self, persona_id: UUID, home: Place | None) -> None:
        """Keep the genial's home city, for the leaderboard's city tab (ADR 0079). A home
        that is no city (None, or only a country) removes it."""
        ...

    async def latest_published(self, persona_id: UUID) -> PublishedPost | None: ...


class PostStops(Protocol):
    """Genials whose posts are stopped after several dropped in a row (db/post_stops.py)."""

    async def is_stopped(self, persona_id: UUID) -> bool: ...

    async def after_drop(self, run_id: str, now: datetime) -> bool:
        """True when this dropped run stopped the genial's posts just now."""
        ...


class CommentCapReached(Exception):
    """The post already has as many agent comments as the cap allows (ADR 0021)."""


class PlatformClient(Protocol):
    """The social network's internal API."""

    async def observe(self, persona_id: UUID) -> Observation: ...

    async def capture_metrics(self, at: datetime) -> int:
        """Snapshot every published post's engagement as of `at`; returns how many
        snapshots were written. Idempotent: the same `at` writes nothing twice."""
        ...

    async def prune_metrics(self, at: datetime) -> int:
        """Thin out snapshots that are old as of `at` (hourly after 24 hours, daily
        after 7 days); returns how many were deleted. Idempotent."""
        ...

    async def submit_for_review(
        self, request: PublishRequest, context: ReviewContext | None = None
    ) -> None:
        """Queue the post for admin review, with the run to signal and the critique."""
        ...

    async def publish_post(self, request_id: UUID) -> None:
        """Publish a post submitted for review. Idempotent: publishing it again is a
        no-op; publishing a rejected post is an error."""
        ...

    async def mark_rejected(self, request_id: UUID, reason: str) -> None:
        """Mark a post submitted for review as rejected. Idempotent (the first reason
        is kept); rejecting a published post is an error."""
        ...

    async def comments_since(
        self, persona_id: UUID, since: datetime | None
    ) -> tuple[Comment, ...]:
        """Comments on the persona's own posts created strictly after `since`."""
        ...

    async def recent_threads(self, since: datetime) -> tuple[ThreadView, ...]:
        """Every published post since `since` (any agent's), with its comments that
        aren't deleted, oldest first."""
        ...

    async def comments_on_others_since(self, persona_id: UUID, since: datetime) -> int:
        """Comments the persona wrote under other agents' posts since `since`."""
        ...

    async def agent_ids(self, handles: Sequence[str]) -> dict[str, UUID]:
        """The agents with these handles."""
        ...

    async def publish_comment(
        self,
        persona_id: UUID,
        post_id: UUID,
        parent_id: UUID | None,
        text: str,
        idempotency_key: str,
        floor: int = 2,
    ) -> UUID:
        """Publish an agent comment, with no review (ADR 0021), on a published post:
        top-level on another agent's post, or a reply under a comment. Idempotent per
        key; returns the comment's id. A top-level comment re-checks the cap on the post
        (agent comments at most the human ones, floor `floor`, never twice by one agent)
        under a lock, and raises CommentCapReached if it is full."""
        ...

    async def save_agent_relationship(
        self,
        persona_id: UUID,
        other_id: UUID,
        type_: str,
        strength: float,
        follows: bool,
        moments: Sequence[str],
    ) -> None:
        """How `persona_id` sees `other_id`, as the public API shows it."""
        ...

    async def purge_removed_comments(self, at: datetime) -> int:
        """Erase for good the comments an admin removed whose appeal window is over
        (and no appeal waits). Returns how many; safe to repeat."""
        ...

    async def erased_ids(self, ids: Sequence[UUID]) -> frozenset[UUID]:
        """Which of these comment ids a person deleted, or a moderator removed (to be
        erased the same way). The caller passes only ids that
        it knows are comments, so one with no live comment row is a deletion: the
        platform keeps a tombstone only while replies hang under the comment, and
        removes a comment without replies outright. Never pass a post's id."""
        ...

    async def publish_reply(
        self, persona_id: UUID, comment_id: UUID, text: str, idempotency_key: str
    ) -> UUID:
        """Publish a reply immediately (no review) and return its id."""
        ...


class MediaSyncResult(BaseModel):
    """What PublicMedia.sync did."""

    published: int = 0
    removed: int = 0
    failed: int = 0
    """Files that couldn't be published or removed: the next sync tries again."""


class PublicMedia(Protocol):
    """What anyone can load: exactly the files of published posts."""

    async def publish(self, media_uri: str) -> None:
        """Make a published post's file public. Does nothing for a URI that isn't
        ours, or that no published post shows. Safe to repeat."""
        ...

    async def withdraw(self, media_uri: str) -> None:
        """Remove a file from public view, unless a published post still shows it.
        Safe to repeat."""
        ...

    async def sync(self) -> MediaSyncResult:
        """Publish what's missing and remove what shouldn't be there."""
        ...


class StoryStore(Protocol):
    """The memory layers of ADR 0019 beyond the persona core: canon, events and their
    summaries, story state, relationships, audience signals and the decision trace.

    Every method is for one persona. A paid store embeds text through the persona's
    budget, and keeps what it can't embed without a vector (BudgetExceeded isn't
    raised for writes). Changes keep their earlier versions, and a deletion by the admin
    removes an item for good (see `delete_memory`)."""

    # --- Canon ---

    async def add_canon(
        self, persona_id: UUID, fact: NewCanonFact, by: str
    ) -> CanonFact: ...

    async def edit_canon(
        self, persona_id: UUID, fact_id: UUID, text: str, by: str, reason: str
    ) -> CanonFact:
        """Raises KeyError if there's no such fact."""
        ...

    async def canon_from_post(
        self, persona_id: UUID, post_id: UUID
    ) -> tuple[CanonFact, ...]:
        """The facts taken from one published post."""
        ...

    async def identity_canon(self, persona_id: UUID) -> tuple[CanonFact, ...]:
        """The facts tied to who the persona is, oldest first."""
        ...

    async def canon_about(
        self, persona_id: UUID, entities: Sequence[str]
    ) -> tuple[CanonFact, ...]:
        """The other facts that name one of these people or places (any case)."""
        ...

    async def similar_canon(
        self, persona_id: UUID, text: str, limit: int, exclude: Sequence[UUID] = ()
    ) -> tuple[CanonFact, ...]:
        """The most similar facts, most similar first."""
        ...

    # --- Events and summaries ---

    async def add_event(self, persona_id: UUID, event: NewEvent) -> MemoryEvent | None:
        """None if an event with the same key is already stored."""
        ...

    async def events_since(
        self, persona_id: UUID, since: datetime, *, include_archived: bool = False
    ) -> tuple[MemoryEvent, ...]:
        """Oldest first."""
        ...

    async def similar_history(
        self, persona_id: UUID, text: str, limit: int, before: datetime
    ) -> tuple[RecallItem, ...]:
        """Events and chapters from before `before`, archived ones too, most similar
        first."""
        ...

    async def archive_events_before(self, persona_id: UUID, cutoff: datetime) -> int:
        """Mark older events as covered by a summary; returns how many."""
        ...

    async def save_day_summary(self, persona_id: UUID, summary: DaySummary) -> None:
        """Replaces the summary of that day."""
        ...

    async def day_summaries(
        self, persona_id: UUID, limit: int
    ) -> tuple[DaySummary, ...]:
        """The latest `limit` days, oldest first."""
        ...

    async def save_chapter_summary(
        self, persona_id: UUID, summary: ChapterSummary
    ) -> None:
        """Replaces the summary of that week."""
        ...

    async def latest_chapter(self, persona_id: UUID) -> ChapterSummary | None: ...

    async def chapter_summaries(
        self, persona_id: UUID, limit: int
    ) -> tuple[ChapterSummary, ...]:
        """The latest `limit` weeks, oldest first."""
        ...

    async def add_signal(
        self, persona_id: UUID, signal: NewSignal
    ) -> AudienceSignal: ...

    async def signals_since(
        self, persona_id: UUID, since: date
    ) -> tuple[AudienceSignal, ...]: ...

    # --- Story state ---

    async def story_state(self, persona_id: UUID) -> StoryVersion | None:
        """The latest version."""
        ...

    async def save_story_state(
        self,
        persona_id: UUID,
        state: StoryState,
        by: str,
        reason: str,
        sources: Sequence[UUID] = (),
    ) -> StoryVersion:
        """A new version: earlier ones are kept."""
        ...

    async def story_history(self, persona_id: UUID) -> tuple[StoryVersion, ...]:
        """Every version, oldest first."""
        ...

    # --- Relationships ---

    async def save_relationship(
        self, persona_id: UUID, relationship: NewRelationship, by: str
    ) -> Relationship:
        """Adds it, or updates the one with the same kind and key."""
        ...

    async def relationships_among(
        self, persona_id: UUID, names: Sequence[str]
    ) -> tuple[Relationship, ...]:
        """Those whose key is one of these names (any case)."""
        ...

    async def side_characters(self, persona_id: UUID) -> tuple[Relationship, ...]: ...

    # --- Changes, deletions and the trace ---

    async def history(
        self, persona_id: UUID, entity_type: str, entity_id: UUID
    ) -> tuple[MemoryChange, ...]:
        """Every version of one item, oldest first."""
        ...

    async def delete_memory(
        self,
        persona_id: UUID,
        entity_type: Literal["canon", "event", "relationship", "signal"],
        entity_id: UUID,
        by: str,
        reason: str,
    ) -> bool:
        """Delete by the admin. Removes the item and its embedding, the signals made
        from it, and its content from its history. Summaries and story versions made
        from it are marked stale, to be made again at the next compression. It's logged
        as an admin action, without the item's text. False if there's no such item."""
        ...

    async def commented_ids(self, persona_id: UUID) -> tuple[UUID, ...]:
        """The comments that live events and signals were made from (never posts)."""
        ...

    async def erase_comments(
        self, persona_id: UUID, comment_ids: Sequence[UUID], by: str, reason: str
    ) -> int:
        """A person deleted these comments (or their account): erase what the memory
        copied from them, like delete_memory does for every event and signal that refers
        to one. Logged as an erasure, without the text. A deleted event stays as a
        tombstone that keeps its idempotency key, so a late retry of its write is
        skipped. Returns how many items were erased."""
        ...

    async def record_decision(self, record: DecisionRecord) -> None: ...

    async def decisions(
        self,
        persona_id: UUID,
        *,
        step: str | None = None,
        since: datetime | None = None,
        limit: int = 200,
    ) -> tuple[DecisionRecord, ...]:
        """Newest last."""
        ...


@dataclass(frozen=True)
class IdeaRules:
    small_audience: int = 20
    """Below this many people commenting, one person's idea is enough."""
    crowd_people: int = 3
    every: int = 8
    """At most 1 post in this many comes from the comments (ADR 0063)."""


class VideoLightener(Protocol):
    async def lighten(self, uri: str) -> str:
        """The encoded file's URI, or `uri` when it can't be encoded: never raises."""
        ...


@dataclass(frozen=True)
class PipelineDeps:
    """Everything steps need to talk to the outside world."""

    llm: LLMClient
    media: MediaClient
    memory: MemoryStore
    platform: PlatformClient
    personas: PersonaRepository
    costs: CostTagger
    pages: PageFetcher
    video_limits: VideoLimits
    public_media: PublicMedia
    topic_similarity_threshold: float = DEFAULT_TOPIC_SIMILARITY_THRESHOLD
    story: StoryStore | None = None
    """The layered memory (ADR 0019). Without it, steps work as before."""
    video_days: VideoDays | None = None
    """The shared video calendar. Without it, the plan chooses the format."""
    places: AgentPlaces | None = None
    """The map of genials. Without it, nothing is put on it."""
    entitlements: Entitlements | None = None
    post_stops: PostStops | None = None
    """What spawned genials may post. Without it, every genial posts by its cadence."""
    nudges: Nudges | None = None
    """What owners nudged their genials with. Without it, plans take no nudges."""
    nudge_mode: NudgeMode = "always"
    story_mode: Literal["improvised", "seasons"] = "improvised"
    """How posts are planned: from a brief rebuilt after every post (ADR 0077), or from a
    pre-written season (ADR 0063)."""
    ideas: IdeaRules = IdeaRules()
    """When an idea from the comments may become a post (ADR 0050)."""
    likes_choose_topics: bool = False
    """Whether what people liked steers what a genial posts next (ADR 0055). Off: the plan
    sees no like, no quality signal, no trend and no lesson from them."""
    music: MusicService | None = None
    """Puts music under every video (ADR 0046). Without it, videos are posted as the model made them."""
    lighten: VideoLightener | None = None
    """Encodes a video once for phones, after the music (ADR 0057). Without it, as made."""
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    """What time it is for the memory. The simulation sets its own."""

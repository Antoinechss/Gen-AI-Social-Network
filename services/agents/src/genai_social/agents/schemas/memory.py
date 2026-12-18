"""The memory layers of ADR 0019 beyond the persona core: canon, events and their
summaries, story state, relationships, audience signals and the decision trace.

All models are frozen. The `New...` models are what a writer gives; the others are what
the store returns, with the ids, versions and times it assigned.
"""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from genai_social.agents.schemas.loop import MomentEnding, MomentKind
from genai_social.agents.schemas.persona import Ratio

MAX_FACT_CHARS = 400
MAX_SIDE_THREADS = 3
OUTLINE_LENGTH = 3

# --- Canon ---

CanonKind = Literal[
    "name", "place", "job", "event", "possession", "relationship", "other"
]


class NewCanonFact(BaseModel):
    """A fact that must never be contradicted."""

    model_config = ConfigDict(frozen=True)

    kind: CanonKind = Field(description="What sort of fact it is.")
    text: str = Field(
        min_length=1,
        max_length=MAX_FACT_CHARS,
        description=f"The fact, in one sentence, at most {MAX_FACT_CHARS} characters.",
    )
    identity: bool = Field(
        default=False,
        description="True if it's tied to who the persona is: always given to planning.",
    )
    entities: tuple[str, ...] = Field(
        default=(),
        description="Names of the people and places it's about.",
    )
    source_post_id: UUID | None = Field(
        default=None, description="The published post it was taken from, if any."
    )


class CanonFact(NewCanonFact):
    fact_id: UUID = Field(description="Identifier of the fact.")
    version: int = Field(ge=1, description="1 when added, plus one for each edit.")
    created_at: AwareDatetime = Field(description="When it was added.")


# --- Events and their summaries ---

EventKind = Literal[
    "post_published",
    "post_rejected",
    "post_dropped",
    "comment_received",
    "reply_sent",
    "comment_flagged",
    "comment_passed",
    "reaction",
    "nudge",
    "other",
]
"""A rejected post is stored as "not published" with its reason (ADR 0019)."""


class NewEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: EventKind = Field(description="What happened.")
    text: str = Field(
        min_length=1, description="What happened, in one or two sentences."
    )
    at: AwareDatetime = Field(description="When it happened.")
    refs: tuple[UUID, ...] = Field(
        default=(), description="Posts and comments it's about."
    )
    key: str | None = Field(
        default=None,
        description="Makes writing it idempotent: the same key is stored once.",
    )


COMMENT_REF_INDEX: dict[str, int] = {
    "reply_sent": 1,
    "comment_flagged": 1,
    "comment_passed": 1,
}
"""Where an event kind keeps the comment it copied words from in `refs` (reply_sent:
post, comment, reply). Only these ids are ever checked for deletion: a post's or an
unknown id is never taken for a deleted comment. A new kind that copies from a human's
comment must be added here."""


def comment_refs(kind: str, refs: Sequence[UUID]) -> tuple[UUID, ...]:
    """The comments an event is made from."""
    index = COMMENT_REF_INDEX.get(kind)
    return (refs[index],) if index is not None and len(refs) > index else ()


class MemoryEvent(NewEvent):
    event_id: UUID = Field(description="Identifier of the event.")
    archived: bool = Field(
        default=False, description="True once a summary covers it. Still searchable."
    )
    deleted: bool = Field(
        default=False,
        description="A tombstone: its words are erased, its key stays. Never recalled.",
    )


class DaySummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    day: date = Field(description="The day it summarises (UTC).")
    text: str = Field(min_length=1, description="What happened that day.")
    sources: tuple[UUID, ...] = Field(
        default=(), description="The events and signals it was made from."
    )
    comment_ids: tuple[UUID, ...] = Field(
        default=(),
        description="The human comments it was made from, so a deletion can erase it.",
    )
    stale: bool = Field(
        default=False,
        description="True if something it was made from was deleted: made again later.",
    )


class ChapterSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    week_start: date = Field(description="The Monday of the week it summarises.")
    text: str = Field(min_length=1, description="What happened that week.")
    sources: tuple[UUID, ...] = Field(
        default=(), description="The events and signals it was made from."
    )
    comment_ids: tuple[UUID, ...] = Field(
        default=(),
        description="The human comments it was made from, so a deletion can erase it.",
    )
    stale: bool = Field(
        default=False,
        description="True if something it was made from was deleted: made again later.",
    )


class ChapterDraft(BaseModel):
    """What the model writes when a week's day summaries become one chapter."""

    model_config = ConfigDict(frozen=True)

    text: str = Field(
        min_length=1,
        description="What happened that week, in one paragraph of at most 120 words.",
    )


class RecallItem(BaseModel):
    """An older event or chapter found by similarity."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["event", "chapter"] = Field(description="What was found.")
    item_id: UUID | None = Field(description="Its id; none for a chapter.")
    text: str = Field(description="Its text.")
    at: AwareDatetime = Field(description="When it happened.")
    similarity: float = Field(description="Cosine similarity to the query.")


class NewSignal(BaseModel):
    """What the audience asks for, found in its comments (written by reflection)."""

    model_config = ConfigDict(frozen=True)

    day: date = Field(description="The day it was found.")
    theme: str = Field(min_length=1, description="The theme the comments share.")
    text: str = Field(min_length=1, description="What the audience seems to want.")
    comment_ids: tuple[UUID, ...] = Field(
        min_length=1, description="The comments behind it."
    )
    sources: tuple[UUID, ...] = Field(
        default=(), description="Memory items it was made from."
    )


class AudienceSignal(NewSignal):
    signal_id: UUID = Field(description="Identifier of the signal.")
    created_at: AwareDatetime = Field(description="When it was stored.")


# --- Story state ---

ArcStage = Literal["setup", "build", "turn", "resolution"]


class Arc(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str = Field(min_length=1, description="Short title.")
    premise: str = Field(description="What the arc is about.")
    stakes: str = Field(description="What's at stake.")
    target_days: int = Field(ge=1, le=30, description="How long it should last.")
    stage: ArcStage = Field(description="Where it is in its lifecycle.")
    started_on: date = Field(description="The day it opened.")


class Thread(BaseModel):
    """A small open loop: a side character, a running joke, a promise."""

    model_config = ConfigDict(frozen=True)

    title: str = Field(min_length=1, description="Short title.")
    note: str = Field(default="", description="What's open about it.")


class OutlineItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    idea: str = Field(min_length=1, description="A loose idea for one post.")
    format: Literal["image", "video"] | None = Field(
        default=None, description="The format it suggests, if any."
    )


class ClosedArc(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str = Field(description="Its title.")
    summary: str = Field(description="What happened.")
    ending: str = Field(description="How it ended.")
    closed_on: date = Field(description="The day it closed.")


class FollowUp(BaseModel):
    """Something a nudge brought into the story: it comes back in a later post until it has
    an ending. Code opens, brings back and closes it; no model writes this list."""

    model_config = ConfigDict(frozen=True)

    title: str = Field(
        min_length=1, description="What the post that brought it was about."
    )
    note: str = Field(default="", description="The angle of that post.")
    opened_on: date = Field(description="The day it was first published.")
    last_on: date = Field(description="The day of the latest post about it.")
    returns: int = Field(default=0, ge=0, description="Later posts about it so far.")


class PostNote(BaseModel):
    """What one published post was like, in a line: what the genial looks back at before it
    plans (ADR 0055). No words of the post: only what kind of moment it was."""

    model_config = ConfigDict(frozen=True)

    kind: MomentKind | None = Field(default=None, description="The kind of moment.")
    mood: str = Field(default="", description="Its mood.")
    place: str = Field(default="", description="Where it was.")
    people: tuple[str, ...] = Field(default=(), description="Who was in it.")
    ending: MomentEnding | None = Field(default=None, description="How it ended.")


LOOKED_BACK = 8
"""The posts a genial looks back at."""


class StoryState(BaseModel):
    """A persona's story: an arc, side threads and an outline."""

    model_config = ConfigDict(frozen=True)

    main_arc: Arc | None = Field(default=None, description="The active arc.")
    side_threads: tuple[Thread, ...] = Field(
        default=(),
        max_length=MAX_SIDE_THREADS,
        description=f"Open side threads, at most {MAX_SIDE_THREADS}.",
    )
    outline: tuple[OutlineItem, ...] = Field(
        default=(),
        max_length=OUTLINE_LENGTH,
        description=f"Ideas for the next posts, at most {OUTLINE_LENGTH}.",
    )
    follow_ups: tuple[FollowUp, ...] = Field(
        default=(), description="What nudges brought in and hasn't ended."
    )
    since_main: int = Field(
        default=0, ge=0, description="Published posts since one served the main arc."
    )
    recent_features: tuple[tuple[str, ...], ...] = Field(
        default=(),
        description="What each of the last published posts showed, newest last.",
    )
    recent_lines: tuple[str, ...] = Field(
        default=(),
        description="The words of each of the last published posts, newest last.",
    )
    recent_posts: tuple[PostNote, ...] = Field(
        default=(),
        max_length=LOOKED_BACK,
        description="What each of the last published posts was like, newest last.",
    )
    life_review_on: date | None = Field(
        default=None,
        description="The day the genial last looked at its life as a whole (ADR 0055).",
    )
    arc_history: tuple[ClosedArc, ...] = Field(
        default=(), description="Closed arcs, all kept."
    )
    goal_progress: dict[str, str] = Field(
        default_factory=dict, description="How far each goal has come."
    )
    last_update: date | None = Field(
        default=None, description="The day the reflection last updated the story."
    )
    place: str | None = Field(
        default=None, description="Where the character is, as the story names it."
    )
    place_country: str | None = Field(
        default=None, description="That place's country, as the story names it."
    )
    public_status: str | None = Field(
        default=None, description="This version's line for the map, if it passed."
    )

    @field_validator("goal_progress")
    @classmethod
    def _short(cls, value: dict[str, str]) -> dict[str, str]:
        return {k: v for k, v in value.items()}


ARC_MIN_DAYS = 7
ARC_MAX_DAYS = 14
"""An arc lasts one to two weeks (the spec)."""


SPECIFIC_ARCS_KEY = "specific_arcs"
"""Validation context of StoryUpdate: arcs must have a specific title and stakes."""


class ArcDraft(BaseModel):
    """A new main arc, as the model proposes it."""

    model_config = ConfigDict(frozen=True)

    title: str = Field(min_length=1, max_length=80, description="Short title.")
    premise: str = Field(min_length=1, description="What the arc is about.")
    stakes: str = Field(min_length=1, description="What is at stake.")
    target_days: int = Field(
        ge=ARC_MIN_DAYS, le=ARC_MAX_DAYS, description="How many days it should last."
    )


class LifeReview(BaseModel):
    """What the genial writes when it looks at its life as a whole, once a week (ADR 0055)."""

    model_config = ConfigDict(frozen=True)

    missing: str = Field(min_length=1, description="What is missing from your life.")
    unseen: str = Field(
        default="", description="Who you haven't seen for a while, if anyone."
    )
    to_try: str = Field(
        min_length=1, description="What you want to try, outside your work."
    )
    new_threads: tuple[Thread, ...] = Field(
        default=(),
        max_length=2,
        description="One or two new threads of your own life, from your answers.",
    )
    close: tuple[str, ...] = Field(
        default=(),
        description="Titles of open threads you are done with, exactly as written.",
    )


class StoryUpdate(BaseModel):
    """What the model writes each day for a persona's story."""

    model_config = ConfigDict(frozen=True)

    arc_summary: str | None = Field(
        default=None, description="If the main arc closes today: what happened in it."
    )
    arc_ending: str | None = Field(
        default=None, description="If the main arc closes today: how it ended."
    )
    new_arc: ArcDraft | None = Field(
        default=None, description="A new main arc, only if there is none."
    )
    arc_rewrite: ArcDraft | None = Field(
        default=None,
        description="Only if you are asked to: the current main arc with a specific "
        "title and concrete stakes. Its target_days are ignored.",
    )
    side_threads: tuple[Thread, ...] = Field(
        default=(),
        max_length=MAX_SIDE_THREADS,
        description=f"Two or three open side threads, at most {MAX_SIDE_THREADS}.",
    )
    outline: tuple[OutlineItem, ...] = Field(
        min_length=1,
        max_length=OUTLINE_LENGTH,
        description=f"The next posts, at most {OUTLINE_LENGTH}: item 1 is posted next.",
    )
    goal_progress: dict[str, str] = Field(
        default_factory=dict, description="How far each goal has come, in a phrase."
    )
    # No length limits here: a status that fails the checks is left out, never a reason
    # to make the story again.
    place: str | None = Field(
        default=None,
        description="Where you are in the story now: the CITY or town you are in, whenever "
        "you are in one (never only its country), else a place name. Null if it hasn't "
        "changed.",
    )
    place_country: str | None = Field(
        default=None, description="That place's country in English, if it has one."
    )
    public_status: str | None = Field(
        default=None,
        description="One line of at most 90 characters on what you're up to, saying "
        "only what your latest published post shows. Null without such a post.",
    )

    @model_validator(mode="after")
    def _specific_arcs(self, info: ValidationInfo) -> "StoryUpdate":
        """Only when the step asks (validation context): recorded updates always decode."""
        if not (info.context or {}).get(SPECIFIC_ARCS_KEY):
            return self
        from genai_social.agents.reasoning.storyline import vague_problem

        for arc in (self.new_arc, self.arc_rewrite):
            if arc is not None and (problem := vague_problem(arc.title, arc.stakes)):
                raise ValueError(problem)
        return self


class StoryVersion(BaseModel):
    model_config = ConfigDict(frozen=True)

    version: int = Field(ge=1, description="1 for the first state, plus one for each.")
    state: StoryState = Field(description="The state.")
    by: str = Field(description="Who wrote it: a step, or an admin.")
    reason: str = Field(description="Why it changed.")
    created_at: AwareDatetime = Field(description="When it was written.")
    stale: bool = Field(
        default=False,
        description="True if something it was made from was deleted: made again later.",
    )
    sources: tuple[UUID, ...] = Field(
        default=(), description="The memory items it was made from."
    )


# --- Relationships ---

RelationshipKind = Literal["human", "side_character", "agent"]
RelationType = Literal[
    "regular",
    "acquaintance",
    "family",
    "friend",
    "rival",
    "crush",
    "couple",
    "ex",
    "fan",
    "other",
]
AGENT_RELATIONS: tuple[RelationType, ...] = (
    "acquaintance",
    "friend",
    "rival",
    "crush",
    "couple",
    "ex",
    "fan",
)
"""What one agent can be to another (ADR 0021): the public API's types."""


class NewRelationship(BaseModel):
    """A regular human, a side character or another agent, as the persona knows them.
    Side characters keep their name, look and personality, so that they're reused the
    same way every time (ADR 0019)."""

    model_config = ConfigDict(frozen=True)

    kind: RelationshipKind = Field(description="What sort of person.")
    key: str = Field(
        min_length=1, description="Their username, name or handle: unique per kind."
    )
    relation: RelationType = Field(
        default="acquaintance", description="How they relate to the persona."
    )
    strength: Ratio = Field(default=0.1, description="How close they are, 0-1.")
    summary: str = Field(default="", description="A short note about them.")
    look: str | None = Field(
        default=None, description="Side characters: how they look."
    )
    personality: str | None = Field(
        default=None, description="Side characters: their personality."
    )
    comment_count: int = Field(
        default=0, ge=0, description="Humans: how many comments they wrote."
    )
    moments: tuple[str, ...] = Field(
        default=(), description="Key moments, oldest first."
    )
    comment_ids: tuple[UUID, ...] = Field(
        default=(),
        description="Humans: the comments the notes were made from (to erase them).",
    )


class Relationship(NewRelationship):
    relationship_id: UUID = Field(description="Identifier of the relationship.")
    updated_at: AwareDatetime = Field(description="When it last changed.")


# --- Changes and the decision trace ---


class MemoryChange(BaseModel):
    """One version of a memory item. After a deletion, `data` is gone for good."""

    model_config = ConfigDict(frozen=True)

    entity_type: Literal["canon", "event", "relationship", "signal"] = Field(
        description="Which layer."
    )
    entity_id: UUID = Field(description="The item.")
    version: int = Field(ge=1, description="Its version.")
    change: Literal["create", "update", "delete"] = Field(description="What happened.")
    data: dict[str, Any] | None = Field(
        description="The item then; none after a deletion."
    )
    by: str = Field(description="Who changed it.")
    reason: str = Field(description="Why.")
    at: AwareDatetime = Field(description="When.")


class DecisionRecord(BaseModel):
    """One step of an agent, or an admin action (ADR 0019 and D2)."""

    model_config = ConfigDict(frozen=True)

    persona_id: UUID = Field(description="The agent.")
    step: str = Field(description="The step, or the admin action.")
    kind: Literal["step", "admin_action", "erasure"] = Field(
        default="step", description="Which. An erasure is a person's own deletion."
    )
    at: AwareDatetime = Field(description="When.")
    run_id: str | None = Field(default=None, description="The workflow run, if any.")
    inputs: dict[str, Any] = Field(
        default_factory=dict,
        description="What it used: ids of memory items, signals and comments.",
    )
    output: dict[str, Any] = Field(
        default_factory=dict, description="What it produced or decided."
    )
    reasoning: str | None = Field(default=None, description="A short reason.")
    model: str | None = Field(default=None, description="The model or tier it used.")
    cost_usd: Decimal | None = Field(default=None, ge=0, description="What it cost.")
    actor: str | None = Field(default=None, description="Admin actions: who.")
